"""Shared USSD gateway: one Nalo callback URL, many team apps behind a root menu.

Teams register their endpoint on the portal (sandbox), test it in the simulator,
and an admin puts it live on the real menu. Apps live in SQLite; sessions in memory.
"""

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse

import boto3
import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

log = logging.getLogger("ussd")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # don't log every app request URL

HERE = Path(__file__).parent
DB_PATH = os.environ.get("DB_PATH", "/data/gateway.db")
APP_TIMEOUT = float(os.environ.get("APP_TIMEOUT_SECONDS", "4"))
SESSION_TTL = 180  # Nalo drops idle sessions after ~3 minutes
MENU_TITLE = os.environ.get("MENU_TITLE", "Choose a service")
SERVICE_CODE = os.environ.get("SERVICE_CODE", "")  # e.g. *920*260#, enables *920*260*0# direct dial
NALO_TOKEN = os.environ.get("NALO_PATH_TOKEN", "")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")
DEBUG_NALO = os.environ.get("DEBUG_NALO", "0") == "1"
ALLOW_PRIVATE_URLS = os.environ.get("ALLOW_PRIVATE_URLS", "0") == "1"  # local dev and tests only
FORMATS = ("gateway", "africastalking", "nalo")
NALO_SMS_URL = "https://sms.nalosolutions.com/smsbackend/Resl_Nalo/send-message/"
NALO_SMS_API_KEY = os.environ.get("NALO_SMS_API_KEY", "")
NALO_SMS_SENDER_ID = os.environ.get("NALO_SMS_SENDER_ID", "")
SMS_DAILY_LIMIT = int(os.environ.get("SMS_DAILY_LIMIT", "50"))  # per app, it's our Nalo credit
R2_ENDPOINT = os.environ.get("R2_ENDPOINT", "")  # https://<account>.r2.cloudflarestorage.com
R2_BUCKET = os.environ.get("R2_BUCKET", "")
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "")
STORAGE_QUOTA_MB = int(os.environ.get("STORAGE_QUOTA_MB", "100"))  # per app
MAX_FILE_MB = 10
VMS_API_URL = os.environ.get("VMS_API_URL", "https://vms-api.votex365.com/api/v1")
VMS_API_KEY = os.environ.get("VMS_API_KEY", "")
# Domains verified in VMS that apps may send from, e.g. "asumics.online"; the first is the default
EMAIL_DOMAINS = [d.strip().lower() for d in os.environ.get("EMAIL_DOMAINS", "").split(",") if d.strip()]
EMAIL_DAILY_LIMIT = int(os.environ.get("EMAIL_DAILY_LIMIT", "100"))  # recipients per app per day, it's our credit

db = sqlite3.connect(DB_PATH, isolation_level=None, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute(
    """create table if not exists apps(
        id text primary key, name text not null, team text not null, contact text not null,
        url text not null, format text not null, secret text not null,
        option text unique, status text not null default 'sandbox', created_at text not null)"""
)
if "sms" not in {r["name"] for r in db.execute("pragma table_info(apps)")}:
    # SMS became its own switch; apps that were live could already send, so they keep it.
    db.execute("alter table apps add column sms integer not null default 0")
    db.execute("update apps set sms = 1 where status = 'live'")
if "storage" not in {r["name"] for r in db.execute("pragma table_info(apps)")}:
    db.execute("alter table apps add column storage integer not null default 0")
if "email" not in {r["name"] for r in db.execute("pragma table_info(apps)")}:
    db.execute("alter table apps add column email integer not null default 0")
db.execute("create table if not exists emails(app_id text not null, recipients integer not null, ok integer not null,"
           " email_id text, created_at text not null)")
db.execute("create table if not exists files(app_id text not null, name text not null, size integer not null,"
           " content_type text not null, created_at text not null, primary key (app_id, name))")
db.execute("create table if not exists sms(app_id text not null, msisdn text not null, ok integer not null,"
           " job_id text, created_at text not null)")

# ponytail: in-memory sessions, one process only; move to Redis if we ever run replicas
sessions: dict[str, dict] = {}
client = httpx.AsyncClient(timeout=APP_TIMEOUT)

app = FastAPI(title="Shared USSD gateway", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


# ---------- apps ----------

def live_apps() -> dict[str, sqlite3.Row]:
    rows = db.execute("select * from apps where status = 'live'").fetchall()
    return {r["option"]: r for r in rows}


def get_app(app_id: str) -> sqlite3.Row | None:
    return db.execute("select * from apps where id = ?", (app_id,)).fetchone()


async def check_url(url: str) -> None:
    """Only public https endpoints: the portal is open, so block requests into our own network."""
    u = urlparse(url)
    if ALLOW_PRIVATE_URLS:
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError("URL must start with http:// or https://")
        return
    if u.scheme != "https" or not u.hostname:
        raise ValueError("URL must start with https://")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(u.hostname, u.port or 443)
    except OSError:
        raise ValueError(f"Can't resolve {u.hostname}") from None
    # ponytail: checked before connecting, so DNS rebinding could slip past; pin the IP if abused
    if any(not ipaddress.ip_address(i[4][0]).is_global for i in infos):
        raise ValueError("URL must point to a public internet address")


# ---------- USSD core ----------

def root_menu(prefix: str = "") -> str:
    apps = live_apps()
    lines = [f"{o}. {apps[o]['name']}" for o in sorted(apps, key=lambda o: (len(o), o))]
    return prefix + MENU_TITLE + "\n" + "\n".join(lines)


def dial_extension(text: str) -> list[str]:
    """'*920*260*0*2#' with SERVICE_CODE '*920*260#' -> ['0', '2']. Nalo drops the '#'."""
    if not SERVICE_CODE or not text.startswith("*"):
        return []
    base = SERVICE_CODE.strip("*#").split("*")
    parts = text.strip("*#").split("*")
    return parts[len(base):] if parts[: len(base)] == base else []


def sign(secret: bytes, ts: str, body: bytes) -> str:
    return hmac.new(secret, ts.encode() + b"." + body, hashlib.sha256).hexdigest()


def encode_request(fmt: str, key: str, s: dict, phone: str, network: str, simulated: bool):
    """(body, content_type) in the format the team's endpoint already speaks."""
    path = s["path"]
    last = path[-1] if path else ""
    if fmt == "africastalking":  # form post; text is cumulative, "" on the first screen
        form = {"sessionId": key, "serviceCode": SERVICE_CODE, "phoneNumber": phone,
                "networkCode": network, "text": "*".join(path)}
        return urlencode(form).encode(), "application/x-www-form-urlencoded"
    if fmt == "nalo":  # MSGTYPE true = new session; first USERDATA is the dialled code
        payload = {"USERID": "gateway", "MSISDN": phone, "NETWORK": network, "SESSIONID": key,
                   "MSGTYPE": not path, "USERDATA": last if path else SERVICE_CODE}
    else:
        payload = {"session_id": key, "phone": phone, "network": network, "input": last,
                   "path": path, "simulated": simulated}
    return json.dumps(payload).encode(), "application/json"


def decode_response(fmt: str, r: httpx.Response) -> tuple[str, bool]:
    """(message, continue_session)."""
    if fmt == "africastalking":
        text = r.text
        if not text.startswith(("CON ", "END ")):
            raise ValueError("reply must start with CON or END")
        return text[4:], text.startswith("CON ")
    data = r.json()
    if fmt == "nalo":
        return str(data["MSG"]), data["MSGTYPE"] in (True, 1, "1", "true", "True")
    return str(data["message"]), not bool(data.get("end", False))


async def call_app(a, key: str, s: dict, phone: str, network: str, simulated: bool):
    body, ctype = encode_request(a["format"], key, s, phone, network, simulated)
    ts = str(int(time.time()))
    try:
        await check_url(a["url"])
        r = await client.post(
            a["url"],
            content=body,
            headers={
                "Content-Type": ctype,
                "X-USSD-Timestamp": ts,
                "X-USSD-Signature": sign(a["secret"].encode(), ts, body),
                "X-USSD-Simulated": "1" if simulated else "0",
            },
        )
        r.raise_for_status()
        return decode_response(a["format"], r)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        log.warning("app %s failed: %s", a["id"], type(e).__name__)
        return f"{a['name']} is not available right now. Please try again later.", False


async def handle(key, phone, text, new, network, simulated, app_id=None):
    """Returns (message, continue_session). app_id pins a simulator session to one app."""
    now = time.monotonic()
    for k in [k for k, v in sessions.items() if now - v["seen"] > SESSION_TTL]:
        del sessions[k]

    text = (text or "").strip()
    s = None if new else sessions.get(key)
    if s is None:
        s = sessions[key] = {"app": app_id, "path": [], "seen": now}
        if app_id is None:
            picks = dial_extension(text)
            if not picks:
                return root_menu(), True
            text, s["path"] = picks[0], picks[1:]
    else:
        s["seen"] = now
        if s["app"] is not None:
            s["path"].append(text)

    if s["app"] is None:
        chosen = live_apps().get(text)
        if chosen is None:
            return root_menu("Invalid choice.\n"), True
        s["app"] = chosen["id"]

    a = get_app(s["app"])
    if a is None or a["status"] == "disabled":
        sessions.pop(key, None)
        return "This service is no longer available.", False
    msg, cont = await call_app(a, key, s, phone, network, simulated)
    if not cont:
        sessions.pop(key, None)
    return msg, cont


# ---------- provider + simulator ----------

def field(body: dict, name: str):
    return body.get(name, body.get(name.lower()))


@app.post("/ussd/nalo/{token}")
async def nalo(token: str, request: Request):
    if not NALO_TOKEN or not hmac.compare_digest(token, NALO_TOKEN):
        raise HTTPException(404)
    body = await request.json()
    msisdn = str(field(body, "MSISDN") or "")
    userdata = str(field(body, "USERDATA") or "")
    msgtype = field(body, "MSGTYPE")
    if DEBUG_NALO:  # shape only; never log the phone number
        log.info("nalo keys=%s MSGTYPE=%r USERDATA=%r", sorted(body), msgtype, userdata)
    key = "nalo:" + str(field(body, "SESSIONID") or msisdn)
    new = msgtype in (True, 1, "1", "true", "True")
    msg, cont = await handle(key, msisdn, userdata, new, str(field(body, "NETWORK") or ""), False)
    return {"USERID": field(body, "USERID"), "MSISDN": msisdn, "MSG": msg, "MSGTYPE": cont}


@app.post("/simulator/ussd")
async def simulate(request: Request):
    b = await request.json()
    app_id = b.get("app_id") or None
    if app_id and get_app(app_id) is None:
        raise HTTPException(404, "No app with that ID")
    key = "sim:" + str(b.get("session_id", ""))
    msg, cont = await handle(key, str(b.get("phone", "")), str(b.get("input", "")),
                             bool(b.get("new")), "SIM", True, app_id)
    return {"message": msg, "end": not cont}


# ---------- portal API ----------

class AppIn(BaseModel):
    name: str = Field(min_length=2, max_length=24)
    team: str = Field(min_length=2, max_length=60)
    contact: str = Field(min_length=3, max_length=100)
    url: str = Field(max_length=300)
    format: str = "gateway"


class AppUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=24)
    url: str | None = Field(None, max_length=300)
    format: str | None = None


def public(a: sqlite3.Row) -> dict:
    return {k: a[k] for k in ("id", "name", "team", "contact", "url", "format", "option", "status")} | {
        "sms": bool(a["sms"]), "storage": bool(a["storage"]), "email": bool(a["email"])}


async def validate(url: str | None, fmt: str | None):
    if fmt is not None and fmt not in FORMATS:
        raise HTTPException(422, f"format must be one of {', '.join(FORMATS)}")
    if url is not None:
        try:
            await check_url(url)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None


def owned(app_id: str, secret: str) -> sqlite3.Row:
    a = get_app(app_id)
    if a is None or not hmac.compare_digest(a["secret"], secret):
        raise HTTPException(404, "No app with that ID and secret")
    return a


# ponytail: no rate limit on registration; sandbox apps can't reach the real menu, add one if spammed
@app.post("/api/apps", status_code=201)
async def register(body: AppIn):
    await validate(body.url, body.format)
    app_id, secret = secrets.token_hex(4), secrets.token_hex(32)
    db.execute(
        "insert into apps(id, name, team, contact, url, format, secret, created_at)"
        " values (?,?,?,?,?,?,?,?)",
        (app_id, body.name.strip(), body.team.strip(), body.contact.strip(), body.url.strip(),
         body.format, secret, datetime.now(UTC).isoformat(timespec="seconds")),
    )
    return {**public(get_app(app_id)), "secret": secret}


@app.get("/api/apps/{app_id}")
async def my_app(app_id: str, x_app_secret: str = Header()):
    return public(owned(app_id, x_app_secret))


@app.patch("/api/apps/{app_id}")
async def update_app(app_id: str, body: AppUpdate, x_app_secret: str = Header()):
    owned(app_id, x_app_secret)
    await validate(body.url, body.format)
    changes = {k: v.strip() for k, v in body.model_dump(exclude_none=True).items()}
    for k, v in changes.items():  # k is a validated model field name
        db.execute(f"update apps set {k} = ? where id = ?", (v, app_id))
    return public(get_app(app_id))


def admin(authorization: str) -> None:
    if not ADMIN_TOKEN or not hmac.compare_digest(authorization, f"Bearer {ADMIN_TOKEN}"):
        raise HTTPException(401)


@app.get("/api/admin/apps")
async def admin_list(authorization: str = Header("")):
    admin(authorization)
    rows = db.execute("select * from apps order by created_at").fetchall()
    return [{**public(a), "created_at": a["created_at"]} for a in rows]


class Approve(BaseModel):
    option: str = Field(pattern=r"^\d{1,2}$")


@app.post("/api/admin/apps/{app_id}/live")
async def admin_live(app_id: str, body: Approve, authorization: str = Header("")):
    admin(authorization)
    if get_app(app_id) is None:
        raise HTTPException(404)
    taken = db.execute("select id from apps where option = ? and id != ?", (body.option, app_id)).fetchone()
    if taken:
        raise HTTPException(409, f"Option {body.option} is taken by {taken['id']}")
    db.execute("update apps set status = 'live', option = ? where id = ?", (body.option, app_id))
    return public(get_app(app_id))


@app.post("/api/admin/apps/{app_id}/{feature}/{state}")
async def admin_feature(app_id: str, feature: str, state: str, authorization: str = Header("")):
    """SMS, storage and email are switched on per app, separately from the menu, so they need no slot."""
    admin(authorization)
    if feature not in ("sms", "storage", "email") or state not in ("on", "off") or get_app(app_id) is None:
        raise HTTPException(404)
    db.execute(f"update apps set {feature} = ? where id = ?", (int(state == "on"), app_id))  # feature is whitelisted
    return public(get_app(app_id))


@app.post("/api/admin/apps/{app_id}/{status}")
async def admin_status(app_id: str, status: str, authorization: str = Header("")):
    admin(authorization)
    if status not in ("sandbox", "disabled") or get_app(app_id) is None:
        raise HTTPException(404)
    db.execute("update apps set status = ?, option = null where id = ?", (status, app_id))
    return public(get_app(app_id))


# ---------- SMS (Nalo) ----------

class SmsIn(BaseModel):
    to: str = Field(max_length=20)
    message: str = Field(min_length=1, max_length=459)  # 3 SMS parts


def to_msisdn(number: str) -> str:
    """0241234567 / +233 24 123 4567 -> 233241234567."""
    n = re.sub(r"\D", "", number)
    return "233" + n[1:] if n.startswith("0") else n


@app.post("/api/apps/{app_id}/sms")
async def send_sms(app_id: str, body: SmsIn, x_app_secret: str = Header()):
    a = owned(app_id, x_app_secret)
    if not a["sms"] or a["status"] == "disabled":  # only apps we switched on spend our Nalo credit
        raise HTTPException(403, "SMS isn't switched on for this app")
    msisdn = to_msisdn(body.to)
    if not re.fullmatch(r"233\d{9}", msisdn):
        raise HTTPException(422, "to must be a Ghana number, e.g. 0241234567 or 233241234567")
    if not NALO_SMS_API_KEY or not NALO_SMS_SENDER_ID:
        raise HTTPException(503, "SMS is not set up on the gateway")
    today = datetime.now(UTC).date().isoformat()
    sent = db.execute("select count(*) from sms where app_id = ? and ok = 1 and created_at >= ?",
                      (app_id, today)).fetchone()[0]
    if sent >= SMS_DAILY_LIMIT:
        raise HTTPException(429, f"Daily limit of {SMS_DAILY_LIMIT} SMS reached")
    # ponytail: count-then-send isn't atomic, so parallel calls can overshoot the limit by a few
    try:
        r = await client.post(NALO_SMS_URL, json={"key": NALO_SMS_API_KEY, "msisdn": msisdn,
                                                  "message": body.message, "sender_id": NALO_SMS_SENDER_ID})
        data = r.json()
    except (httpx.HTTPError, ValueError):
        data = {}
    ok = str(data.get("status")) == "1701"  # Nalo's success code; 1025 = out of credit, 1707 = bad sender
    db.execute("insert into sms(app_id, msisdn, ok, job_id, created_at) values (?,?,?,?,?)",
               (app_id, msisdn, int(ok), data.get("job_id"), datetime.now(UTC).isoformat(timespec="seconds")))
    if not ok:
        log.warning("sms for app %s failed: nalo status %r", app_id, data.get("status"))
        raise HTTPException(502, "SMS provider rejected the message")
    return {"sent": True, "job_id": data.get("job_id"), "remaining_today": SMS_DAILY_LIMIT - sent - 1}


# ---------- Email (VMS) ----------

EMAIL = re.compile(r"[^@\s<>\"',;]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


class EmailIn(BaseModel):
    to: str | list[str]
    subject: str = Field(min_length=1, max_length=200)
    html: str = Field(min_length=1, max_length=200_000)
    text: str | None = Field(None, max_length=100_000)  # plain-text copy for mail apps that skip HTML
    from_name: str | None = Field(None, max_length=60)
    from_email: str | None = Field(None, max_length=100)  # must be on one of EMAIL_DOMAINS


@app.post("/api/apps/{app_id}/email")
async def send_email(app_id: str, body: EmailIn, x_app_secret: str = Header(),
                     idempotency_key: str | None = Header(None, max_length=100)):
    a = owned(app_id, x_app_secret)
    if not a["email"] or a["status"] == "disabled":  # only apps we switched on spend our VMS credit
        raise HTTPException(403, "Email isn't switched on for this app")
    to = [body.to] if isinstance(body.to, str) else body.to
    to = [t.strip() for t in to]
    if not 1 <= len(to) <= 10 or not all(EMAIL.fullmatch(t) for t in to):
        raise HTTPException(422, "to must be 1 to 10 email addresses")
    if not VMS_API_KEY or not EMAIL_DOMAINS:
        raise HTTPException(503, "Email is not set up on the gateway")
    sender = (body.from_email or f"no-reply@{EMAIL_DOMAINS[0]}").strip().lower()
    if not EMAIL.fullmatch(sender) or sender.rsplit("@", 1)[1] not in EMAIL_DOMAINS:
        raise HTTPException(422, f"from_email must end in @{' or @'.join(EMAIL_DOMAINS)}")
    name = (body.from_name or a["name"]).strip()
    if not name or any(ch in name for ch in '<>"\r\n'):  # it goes into a mail header
        raise HTTPException(422, "from_name can't contain < > \" or line breaks")
    today = datetime.now(UTC).date().isoformat()
    sent = db.execute("select coalesce(sum(recipients), 0) from emails where app_id = ? and ok = 1"
                      " and created_at >= ?", (app_id, today)).fetchone()[0]
    if sent + len(to) > EMAIL_DAILY_LIMIT:
        raise HTTPException(429, f"Daily limit of {EMAIL_DAILY_LIMIT} recipients reached")
    # ponytail: count-then-send isn't atomic, so parallel calls can overshoot the limit by a few
    payload = {"from": f"{name} <{sender}>", "to": to, "subject": body.subject, "html": body.html}
    if body.text:
        payload["text"] = body.text
    headers = {"Authorization": f"Bearer {VMS_API_KEY}"}
    if idempotency_key:  # VMS returns the first result for a repeat, so retries don't send twice
        headers["Idempotency-Key"] = f"{app_id}:{idempotency_key}"
    try:
        r = await client.post(f"{VMS_API_URL}/emails", json=payload, headers=headers, timeout=15)
        data = r.json()
    except (httpx.HTTPError, ValueError):
        r, data = None, {}
    ok = r is not None and r.status_code in (200, 201, 202)
    db.execute("insert into emails(app_id, recipients, ok, email_id, created_at) values (?,?,?,?,?)",
               (app_id, len(to), int(ok), data.get("id") if ok else None,
                datetime.now(UTC).isoformat(timespec="seconds")))
    if not ok:
        status = r.status_code if r is not None else None
        log.warning("email for app %s failed: vms status %r", app_id, status)
        err = data.get("error") if isinstance(data, dict) else None
        msg = err.get("message") if isinstance(err, dict) else None
        if status in (400, 404, 409, 422) and msg:  # their request was wrong; tell them why
            raise HTTPException(422, f"Email provider refused it: {msg}")
        raise HTTPException(502, "Email provider rejected the message")
    return {"sent": True, "id": data.get("id"), "recipients": data.get("recipients", []),
            "remaining_today": EMAIL_DAILY_LIMIT - sent - len(to)}


# ---------- Storage (Cloudflare R2, S3 API) ----------
# Each app gets its own folder, toolkit/<app_id>/, in the shared bucket, and a size quota.
# Files go through the gateway on upload (so we can enforce size and quota) and come back
# as short-lived signed links, so downloads never pass through this server.

s3 = boto3.client("s3", endpoint_url=R2_ENDPOINT or None, region_name="auto",
                  aws_access_key_id=R2_ACCESS_KEY_ID or None, aws_secret_access_key=R2_SECRET_ACCESS_KEY or None)
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}(/[A-Za-z0-9][A-Za-z0-9._-]{0,99}){0,4}")


def storage_app(app_id: str, secret: str, name: str | None = None) -> sqlite3.Row:
    a = owned(app_id, secret)
    if not a["storage"] or a["status"] == "disabled":
        raise HTTPException(403, "Storage isn't switched on for this app")
    if not (R2_ENDPOINT and R2_BUCKET and R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY):
        raise HTTPException(503, "Storage is not set up on the gateway")
    if name is not None and (not FILE_NAME.fullmatch(name) or ".." in name):
        raise HTTPException(422, "Use letters, digits, '.', '_', '-' and up to 4 '/' in file names")
    return a


def file_out(r: sqlite3.Row) -> dict:
    return {k: r[k] for k in ("name", "size", "content_type", "created_at")}


@app.put("/api/apps/{app_id}/files/{name:path}", status_code=201)
async def put_file(app_id: str, name: str, request: Request, x_app_secret: str = Header()):
    storage_app(app_id, x_app_secret, name)
    if int(request.headers.get("content-length") or 0) > MAX_FILE_MB * 1_000_000:
        raise HTTPException(413, f"Files can be up to {MAX_FILE_MB} MB")
    body = await request.body()  # ponytail: read into memory; fine at 10 MB, stream if the limit grows
    if not body:
        raise HTTPException(422, "Empty file")
    if len(body) > MAX_FILE_MB * 1_000_000:
        raise HTTPException(413, f"Files can be up to {MAX_FILE_MB} MB")
    used = db.execute("select coalesce(sum(size), 0) from files where app_id = ? and name != ?",
                      (app_id, name)).fetchone()[0]
    if used + len(body) > STORAGE_QUOTA_MB * 1_000_000:
        raise HTTPException(507, f"This would go over your {STORAGE_QUOTA_MB} MB storage quota")
    ctype = request.headers.get("content-type") or "application/octet-stream"
    await asyncio.to_thread(s3.put_object, Bucket=R2_BUCKET, Key=f"toolkit/{app_id}/{name}", Body=body,
                            ContentType=ctype)
    db.execute("insert or replace into files values (?,?,?,?,?)",
               (app_id, name, len(body), ctype, datetime.now(UTC).isoformat(timespec="seconds")))
    return file_out(db.execute("select * from files where app_id = ? and name = ?", (app_id, name)).fetchone())


@app.get("/api/apps/{app_id}/files")
async def list_files(app_id: str, x_app_secret: str = Header()):
    storage_app(app_id, x_app_secret)
    rows = db.execute("select * from files where app_id = ? order by name", (app_id,)).fetchall()
    used = sum(r["size"] for r in rows)
    return {"files": [file_out(r) for r in rows], "used_bytes": used, "quota_bytes": STORAGE_QUOTA_MB * 1_000_000}


def stored(app_id: str, name: str) -> sqlite3.Row:
    r = db.execute("select * from files where app_id = ? and name = ?", (app_id, name)).fetchone()
    if r is None:
        raise HTTPException(404, "No file with that name")
    return r


@app.get("/api/apps/{app_id}/files/{name:path}")
async def get_file(app_id: str, name: str, x_app_secret: str = Header()):
    """A signed download link valid for 15 minutes. Hand it to a browser or app as it is."""
    storage_app(app_id, x_app_secret, name)
    r = stored(app_id, name)
    url = s3.generate_presigned_url("get_object", Params={"Bucket": R2_BUCKET, "Key": f"toolkit/{app_id}/{name}"},
                                    ExpiresIn=900)
    return file_out(r) | {"url": url, "expires_in": 900}


@app.delete("/api/apps/{app_id}/files/{name:path}", status_code=204)
async def delete_file(app_id: str, name: str, x_app_secret: str = Header()):
    storage_app(app_id, x_app_secret, name)
    stored(app_id, name)
    await asyncio.to_thread(s3.delete_object, Bucket=R2_BUCKET, Key=f"toolkit/{app_id}/{name}")
    db.execute("delete from files where app_id = ? and name = ?", (app_id, name))


# ---------- pages ----------

@app.get("/")
async def portal():
    return FileResponse(HERE / "static" / "index.html")


@app.get("/admin")
async def admin_page():
    return FileResponse(HERE / "static" / "admin.html")


@app.get("/simulator")
async def simulator_redirect():
    return RedirectResponse("/#top")


@app.get("/agent.md")
async def agent_prompt():
    return FileResponse(HERE / "static" / "agent.md", media_type="text/markdown; charset=utf-8")


@app.get("/api/info")
async def info():
    return {"service_code": SERVICE_CODE, "menu": root_menu()}


@app.get("/health")
async def health():
    return {"status": "ok", "apps": len(live_apps())}
