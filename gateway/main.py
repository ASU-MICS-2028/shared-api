"""Shared toolkit: one USSD code, SMS, storage, email and payments for every class project.

Class members sign in on the portal with a code sent to their email, register their
apps and switch on what they need. Apps live in SQLite; USSD sessions in memory.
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
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlparse

import boto3
import httpx
from fastapi.exception_handlers import http_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi import BackgroundTasks, Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from gateway import emails

log = logging.getLogger("ussd")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # don't log every app request URL

HERE = Path(__file__).parent
DB_PATH = os.environ.get("DB_PATH", "/data/kit.db")
APP_TIMEOUT = float(os.environ.get("APP_TIMEOUT_SECONDS", "4"))
SESSION_TTL = 180  # Nalo drops idle sessions after ~3 minutes
MENU_TITLE = os.environ.get("MENU_TITLE", "Choose a service")
SERVICE_CODE = os.environ.get("SERVICE_CODE", "")  # e.g. *920*260#, enables *920*260*0# direct dial
NALO_TOKEN = os.environ.get("NALO_PATH_TOKEN", "")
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
PAYMENT_API_URL = os.environ.get("PAYMENT_API_URL", "https://utilities.votex365.com/api/v1/partner").rstrip("/")
PAYMENT_API_KEY = os.environ.get("PAYMENT_API_KEY", "")  # vxp_test_… (no money moves) or vxp_live_…
PAYMENT_WEBHOOK_SECRET = os.environ.get("PAYMENT_WEBHOOK_SIGNING_SECRET", "")
COMPUTE_URL = os.environ.get("COMPUTE_URL", "")  # the compute service, which holds the Coolify token
COMPUTE_KEY = os.environ.get("COMPUTE_KEY", "")
APPS_PER_MEMBER = 5  # the daily limits are per app, so this caps what one person can spend
LOGIN_DAYS = 30


def parse_members(text: str) -> dict[str, frozenset[str]]:
    """One person per line (or per ';'), with any of their addresses: {address: all their addresses}."""
    people = [frozenset(a.lower() for a in re.findall(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+", line))
              for line in re.split(r"\\n|[\n;]", text)]  # some hosts store a line break as a literal \\n
    if any(len(person) > 4 for person in people):  # lost line breaks would let people see each other's secrets
        log.error("CLASS_MEMBERS ignored: more than 4 addresses on one line. Put each person on their own line")
        return {}
    return {address: person for person in people for address in person}


# The class list is personal data: it stays in the environment, never in this public repo
MEMBERS = parse_members(os.environ.get("CLASS_MEMBERS", ""))

db = sqlite3.connect(DB_PATH, isolation_level=None, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute(
    """create table if not exists apps(
        id text primary key, owner text not null, name text not null, url text not null, format text not null,
        secret text not null, option text unique, sms integer not null default 0,
        storage integer not null default 0, email integer not null default 0, created_at text not null)"""
)
db.execute("create table if not exists logins(token_hash text primary key, email text not null, expires real not null)")
db.execute("create table if not exists emails(app_id text not null, recipients integer not null, ok integer not null,"
           " email_id text, created_at text not null)")
db.execute("create table if not exists files(app_id text not null, name text not null, size integer not null,"
           " content_type text not null, created_at text not null, primary key (app_id, name))")
db.execute("create table if not exists sms(app_id text not null, msisdn text not null, ok integer not null,"
           " job_id text, created_at text not null)")
# One row per USSD callback and per call an app's backend makes, kept LOG_DAYS for the Logs page.
db.execute("create table if not exists requests(app_id text not null, kind text not null, method text not null,"
           " path text not null, status integer not null, ms integer not null, note text, created_at text not null)")
db.execute("create index if not exists requests_by_app on requests(app_id, created_at)")
# id is Votex's payment id; reference is the app's own. Kept when an app is deleted: they're money records.
db.execute("create table if not exists payments(id text primary key, app_id text not null, reference text not null,"
           " amount real not null, status text not null, livemode integer not null, notify_url text,"
           " metadata text, created_at text not null, paid_at text)")
db.execute("create index if not exists payments_by_app on payments(app_id, reference)")
try:  # apps made before payments existed
    db.execute("alter table apps add column payments integer not null default 0")
except sqlite3.OperationalError:
    pass
LOG_DAYS = 14
SLOW_MS = 2000  # Nalo gives up on a menu after about 4 seconds, so 2 is worth a warning

# ponytail: in-memory sessions, one process only; move to Redis if we ever run replicas
sessions: dict[str, dict] = {}
client = httpx.AsyncClient(timeout=APP_TIMEOUT)

app = FastAPI(title="Shared toolkit", docs_url=None, redoc_url=None)


BACKEND_CALL = re.compile(r"/api/apps/([0-9a-f]{8})/(sms|email|files|payments)(/.*)?")


@app.middleware("http")
async def log_backend_calls(request: Request, call_next):
    """Calls from a team's backend (they carry X-App-Secret) go in the request log, failed ones too."""
    m = BACKEND_CALL.fullmatch(request.url.path)
    if not m or "x-app-secret" not in request.headers:
        return await call_next(request)
    started = time.monotonic()
    response = await call_next(request)
    a = get_app(m[1])
    if a is not None and hmac.compare_digest(a["secret"].encode(), request.headers["x-app-secret"].encode()):
        note = getattr(request.state, "problem", None)  # only owners see the log, so log only real owners
        record(a["id"], "files" if m[2] == "files" else m[2], request.method, request.url.path.split(f"/{m[1]}", 1)[1],
               response.status_code, started, note)
    return response


@app.middleware("http")
async def same_origin_only(request: Request, call_next):
    """Class apps share our parent domain, so SameSite cookies alone don't stop them posting as a member."""
    origin = request.headers.get("origin")
    if origin and request.method not in ("GET", "HEAD") and urlparse(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "Call the toolkit from your backend, not from a browser"}, 403)
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.exception_handler(StarletteHTTPException)
async def remember_problem(request: Request, exc: StarletteHTTPException):
    """Keeps the error's words for the request log; the answer itself is FastAPI's usual one."""
    request.state.problem = str(exc.detail)
    return await http_exception_handler(request, exc)


app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


# ---------- apps ----------

def active(a: sqlite3.Row) -> bool:
    """Taking someone off the class list switches their apps off too."""
    return a["owner"] in MEMBERS


def live_apps() -> dict[str, sqlite3.Row]:
    rows = db.execute("select * from apps where option is not null").fetchall()
    return {r["option"]: r for r in rows if active(r)}


def get_app(app_id: str) -> sqlite3.Row | None:
    return db.execute("select * from apps where id = ?", (app_id,)).fetchone()


async def check_url(url: str) -> None:
    """Only public https endpoints: members choose these, so block requests into our own network."""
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
    started, status, note = time.monotonic(), 0, None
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
        status = r.status_code
        r.raise_for_status()
        return decode_response(a["format"], r)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        log.warning("app %s failed: %s", a["id"], type(e).__name__)
        note = callback_problem(e, status)
        return f"{a['name']} is not available right now. Please try again later.", False
    finally:
        record(a["id"], "ussd", "POST", "simulator" if simulated else "callback", status, started, note)


def callback_problem(e: Exception, status: int) -> str:
    """What went wrong, in words a student can act on."""
    if isinstance(e, httpx.TimeoutException):
        return f"No reply within {APP_TIMEOUT:g} s"
    if isinstance(e, httpx.HTTPStatusError):
        return f"Your endpoint answered {status}"
    if isinstance(e, httpx.HTTPError):
        return "Couldn't reach your endpoint"
    if isinstance(e, ValueError) and str(e).startswith(("URL", "Only", "That")):
        return str(e)
    return "The reply wasn't in the format this app uses"


def record(app_id: str, kind: str, method: str, path: str, status: int, started: float, note: str | None = None):
    ms = int((time.monotonic() - started) * 1000)
    db.execute("insert into requests values (?,?,?,?,?,?,?,?)",
               (app_id, kind, method, path[:200], status, ms, note, datetime.now(UTC).isoformat(timespec="seconds")))


def prune_logs() -> None:
    cutoff = (datetime.now(UTC) - timedelta(days=LOG_DAYS)).isoformat(timespec="seconds")
    db.execute("delete from requests where created_at < ?", (cutoff,))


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
    if a is None or not active(a):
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


# ---------- sign in ----------
# A 6-digit code goes to an address on the class list. Every answer is the same whether or not
# the address is on it, so the page can't be used to find out who is in the class.

CODE_TTL, CODE_TRIES, CODE_WAIT, CODES_PER_HOUR = 600, 5, 60, 5
codes: dict[str, dict] = {}  # ponytail: in memory like the USSD sessions, so a restart just means asking again


class LoginIn(BaseModel):
    email: str = Field(max_length=254)


class VerifyIn(LoginIn):
    code: str = Field(max_length=20)


async def send_code(email: str, code: str) -> None:
    subject, html, text = emails.sign_in_code(code)
    ok, status, _ = await vms_send({
        "from": f"Shared toolkit <no-reply@{EMAIL_DOMAINS[0]}>", "to": [email],
        "subject": subject, "html": html, "text": text})
    if not ok:
        log.warning("sign-in code not sent: vms status %r", status)


@app.post("/api/login", status_code=202)
async def login(body: LoginIn, tasks: BackgroundTasks):
    if not VMS_API_KEY or not EMAIL_DOMAINS or not MEMBERS:
        raise HTTPException(503, "Sign-in is not set up on the gateway")
    email, now = body.email.strip().lower(), time.monotonic()
    if email in MEMBERS:
        sent = [t for t in codes.get(email, {}).get("sent", []) if now - t < 3600]
        if len(sent) < CODES_PER_HOUR and not (sent and now - sent[-1] < CODE_WAIT):
            code = f"{secrets.randbelow(10**6):06}"
            codes[email] = {"code": code, "expires": now + CODE_TTL, "tries": CODE_TRIES, "sent": [*sent, now]}
            tasks.add_task(send_code, email, code)
    return {"detail": "If that address is on the class list, a code is on its way."}


@app.post("/api/login/verify")
async def verify(body: VerifyIn, response: Response):
    email = body.email.strip().lower()
    c = codes.get(email)
    good = False
    if c and c["tries"] > 0 and time.monotonic() < c["expires"]:
        c["tries"] -= 1
        good = hmac.compare_digest(c["code"].encode(), re.sub(r"\s", "", body.code).encode())
    if not good or email not in MEMBERS:
        raise HTTPException(401, "That code is wrong or has expired")
    c["tries"] = 0  # one use; keep "sent" so the hourly limit still counts
    token = secrets.token_urlsafe(32)
    db.execute("delete from logins where expires < ?", (time.time(),))
    db.execute("insert into logins values (?,?,?)", (token_hash(token), email, time.time() + LOGIN_DAYS * 86400))
    response.set_cookie(COOKIE, token, max_age=LOGIN_DAYS * 86400, secure=True, httponly=True, samesite="lax")
    return {"email": email}


COOKIE = "__Host-kit"  # the prefix stops other class apps on our parent domain from setting it


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def member(token: str = Cookie("", alias=COOKIE)) -> str:
    r = db.execute("select email from logins where token_hash = ? and expires > ?",
                   (token_hash(token), time.time())).fetchone()
    if r is None or r["email"] not in MEMBERS:
        raise HTTPException(401, "Sign in first")
    return r["email"]


@app.post("/api/logout", status_code=204)
async def logout(response: Response, token: str = Cookie("", alias=COOKIE)):
    db.execute("delete from logins where token_hash = ?", (token_hash(token),))
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax")


# ---------- portal API ----------

class AppIn(BaseModel):
    """Everything a member can set. On an update, whatever isn't sent stays as it is."""
    name: str = Field(min_length=2, max_length=24, pattern=r"^[^\x00-\x1f]+$")
    url: str = Field("", max_length=300)  # only USSD needs one
    format: str = "gateway"
    option: str | None = Field(None, pattern=r"^(0|[1-9]\d?)$")  # menu number; null = not on the menu
    sms: bool = False
    storage: bool = False
    email: bool = False
    payments: bool = False


class AppUpdate(AppIn):
    name: str = Field("", min_length=2, max_length=24, pattern=r"^[^\x00-\x1f]+$")


def public(a: sqlite3.Row) -> dict:
    return {k: a[k] for k in ("id", "name", "url", "format", "option", "secret")} | {
        k: bool(a[k]) for k in ("sms", "storage", "email", "payments")}


def apps_of(email: str) -> list[sqlite3.Row]:
    """Someone with two addresses on the list sees the same apps from both."""
    rows = db.execute("select * from apps order by created_at").fetchall()
    return [a for a in rows if a["owner"] in MEMBERS[email]]


async def check(new: dict) -> dict:
    """Check the whole app as it will be, before it's written."""
    if new["format"] not in FORMATS:
        raise HTTPException(422, f"format must be one of {', '.join(FORMATS)}")
    new["name"], new["url"] = new["name"].strip(), new["url"].strip()
    if len(new["name"]) < 2:
        raise HTTPException(422, "name is too short")
    if new["url"]:
        try:
            await check_url(new["url"])
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    elif new["option"] is not None:
        raise HTTPException(422, "Add your endpoint URL before taking a menu number")
    return new


def write(app_id: str, new: dict) -> dict:
    if new["option"] is not None:
        other = db.execute("select * from apps where option = ? and id != ?", (new["option"], app_id)).fetchone()
        if other and active(other):
            raise HTTPException(409, f"Menu number {new['option']} is taken by {other['name']}")
        if other:  # its owner has left the class list
            db.execute("update apps set option = null where id = ?", (other["id"],))
    db.execute("insert into apps(id, owner, name, url, format, secret, option, sms, storage, email, payments, created_at)"
               " values (:id,:owner,:name,:url,:format,:secret,:option,:sms,:storage,:email,:payments,:created_at)"
               " on conflict(id) do update set name=:name, url=:url, format=:format, option=:option,"
               " sms=:sms, storage=:storage, email=:email, payments=:payments", new)
    return public(get_app(app_id))


@app.get("/api/me")
async def me(response: Response, email: str = Depends(member)):
    response.headers["Cache-Control"] = "no-store"  # it carries the secrets
    return {"email": email, "apps": [public(a) for a in apps_of(email)],
            "taken": sorted(live_apps(), key=int), "max_apps": APPS_PER_MEMBER}


@app.post("/api/apps", status_code=201)
async def register(body: AppIn, email: str = Depends(member)):
    new = await check(body.model_dump())
    if len(apps_of(email)) >= APPS_PER_MEMBER:
        raise HTTPException(409, f"You can have up to {APPS_PER_MEMBER} apps. Change one you already have")
    new |= {"id": secrets.token_hex(4), "owner": email, "secret": secrets.token_hex(32),
            "created_at": datetime.now(UTC).isoformat(timespec="seconds")}
    return write(new["id"], new)


def my_app(app_id: str, email: str = Depends(member)) -> sqlite3.Row:
    mine = next((a for a in apps_of(email) if a["id"] == app_id), None)
    if mine is None:
        raise HTTPException(404, "You have no app with that ID")
    return mine


@app.patch("/api/apps/{app_id}")
async def update_app(app_id: str, body: AppUpdate, mine: sqlite3.Row = Depends(my_app)):
    return write(app_id, await check(dict(mine) | body.model_dump(exclude_unset=True)))


@app.post("/api/apps/{app_id}/secret")
async def new_secret(app_id: str, mine: sqlite3.Row = Depends(my_app)):
    """For a leaked secret: the old one stops working at once."""
    db.execute("update apps set secret = ? where id = ?", (secrets.token_hex(32), app_id))
    return public(get_app(app_id))


@app.delete("/api/apps/{app_id}", status_code=204)
async def delete_app(app_id: str, mine: sqlite3.Row = Depends(my_app)):
    """Gone for good: the menu number, the stored files and everything the app sent."""
    names = [r["name"] for r in db.execute("select name from files where app_id = ?", (app_id,))]
    if names and R2_BUCKET:
        for i in range(0, len(names), 1000):  # the S3 API takes up to 1000 keys a call
            await asyncio.to_thread(s3.delete_objects, Bucket=R2_BUCKET, Delete={
                "Objects": [{"Key": f"toolkit/{app_id}/{n}"} for n in names[i:i + 1000]], "Quiet": True})
    for table in ("files", "sms", "emails", "requests", "apps"):
        db.execute(f"delete from {table} where {'id' if table == 'apps' else 'app_id'} = ?", (app_id,))  # noqa: S608
    for k in [k for k, v in sessions.items() if v.get("app") == app_id]:
        del sessions[k]


@app.get("/api/logs")
async def logs(app: str = "", kind: str = "", problems: bool = False, email: str = Depends(member)):
    """The member's request log, newest first. problems=true keeps failures and slow replies only."""
    prune_logs()
    mine = {a["id"]: a["name"] for a in apps_of(email)}
    ids = [app] if app else list(mine)
    if not ids or (app and app not in mine):
        return {"days": LOG_DAYS, "slow_ms": SLOW_MS, "entries": []}
    where = f"app_id in ({','.join('?' * len(ids))})"
    args: list = list(ids)
    if kind:
        where += " and kind = ?"
        args.append(kind)
    if problems:
        where += " and (status = 0 or status >= 400 or ms >= ?)"
        args.append(SLOW_MS)
    rows = db.execute(f"select * from requests where {where} order by created_at desc, rowid desc limit 200",  # noqa: S608
                      args).fetchall()
    return {"days": LOG_DAYS, "slow_ms": SLOW_MS,
            "entries": [{"app_id": r["app_id"], "app": mine[r["app_id"]], "kind": r["kind"], "method": r["method"],
                         "path": r["path"], "status": r["status"], "ms": r["ms"], "note": r["note"],
                         "at": r["created_at"]} for r in rows]}


# ---------- compute, passed through to the compute service ----------
# The kit only says who is asking. The member's own app secret is added here when a stack is
# linked to one of their apps, so it never travels through the browser.

compute_client = httpx.AsyncClient(timeout=40)
COMPUTE_PATH = re.compile(r"groups|github/(link|sync|me)|stacks(/[0-9a-f]{8}(/setup|/envs/(dev|staging|production)(/(deploy|keep|stop|start))?)?)?")


@app.api_route("/api/compute/{path:path}", methods=["GET", "POST", "PATCH", "DELETE"])
async def compute(path: str, request: Request, email: str = Depends(member)):
    if not COMPUTE_URL or not COMPUTE_KEY:
        raise HTTPException(503, "Compute isn't switched on yet")
    if not COMPUTE_PATH.fullmatch(path):
        raise HTTPException(404, "Not found")
    body = await request.json() if request.method in ("POST", "PATCH") and await request.body() else None
    if path == "stacks" and request.method == "POST" and isinstance(body, dict):
        body.pop("toolkit_app_secret", None)
        if body.get("toolkit_app_id"):
            linked = next((a for a in apps_of(email) if a["id"] == body["toolkit_app_id"]), None)
            if linked is None:
                raise HTTPException(404, "You have no app with that ID")
            body["toolkit_app_secret"] = linked["secret"]
    try:
        r = await compute_client.request(request.method, f"{COMPUTE_URL.rstrip('/')}/{path}", json=body,
                                         params=request.query_params,
                                         headers={"Authorization": f"Bearer {COMPUTE_KEY}", "X-Member": email})
    except httpx.HTTPError:
        raise HTTPException(502, "Couldn't reach the compute service") from None
    if r.status_code == 204:
        return Response(status_code=204)
    try:
        return JSONResponse(r.json(), r.status_code)
    except ValueError:
        return JSONResponse({"detail": "The compute service gave an answer we couldn't read"}, 502)


async def ask_compute(method: str, path: str, email: str, body: dict | None = None) -> httpx.Response:
    if not COMPUTE_URL or not COMPUTE_KEY:
        raise HTTPException(503, "Compute isn't switched on yet")
    try:
        return await compute_client.request(method, f"{COMPUTE_URL.rstrip('/')}/{path}", json=body,
                                            headers={"Authorization": f"Bearer {COMPUTE_KEY}", "X-Member": email})
    except httpx.HTTPError:
        raise HTTPException(502, "Couldn't reach the compute service") from None


@app.get("/api/github/link")
async def github_link(email: str = Depends(member)):
    """Sends the member to GitHub to say which account is theirs. Their group comes from their team."""
    r = await ask_compute("GET", "github/link", email)
    if r.status_code != 200:
        return RedirectResponse(f"/console/stacks?{urlencode({'link_error': r.json().get('detail', 'Linking failed')})}", 303)
    return RedirectResponse(r.json()["url"], 303)


@app.get("/api/github/callback")
async def github_callback(code: str = "", state: str = "", error: str = "", email: str = Depends(member)):
    if error or not code:
        return RedirectResponse(f"/console/stacks?{urlencode({'link_error': 'GitHub sign-in was cancelled'})}", 303)
    r = await ask_compute("POST", "github/callback", email, {"code": code[:100], "state": state[:100]})
    data = r.json() if r.content else {}
    if r.status_code != 200:
        return RedirectResponse(f"/console/stacks?{urlencode({'link_error': data.get('detail', 'Linking failed')})}", 303)
    return RedirectResponse(f"/console/stacks?{urlencode({'linked': data['login']})}", 303)


# ---------- usage, for the portal ----------
# Read-only views of what the gateway already records. Phone numbers are shortened so the
# portal never shows a full number to everyone in a group.

def short_number(msisdn: str) -> str:
    return f"+{msisdn[:3]} {msisdn[3:5]} ••• {msisdn[-3:]}" if len(msisdn) >= 8 else "•••"


def usage_of(app_id: str, day: str) -> dict:
    sms_n = db.execute("select count(*) from sms where app_id = ? and ok = 1 and created_at >= ?",
                       (app_id, day)).fetchone()[0]
    mail_n = db.execute("select coalesce(sum(recipients), 0) from emails where app_id = ? and ok = 1"
                        " and created_at >= ?", (app_id, day)).fetchone()[0]
    files = db.execute("select count(*), coalesce(sum(size), 0) from files where app_id = ?", (app_id,)).fetchone()
    return {"sms_today": sms_n, "emails_today": mail_n, "files": files[0], "storage_bytes": files[1]}


def limits() -> dict:
    return {"sms_daily": SMS_DAILY_LIMIT, "email_daily": EMAIL_DAILY_LIMIT,
            "storage_bytes": STORAGE_QUOTA_MB * 1_000_000, "file_bytes": MAX_FILE_MB * 1_000_000}


@app.get("/api/usage")
async def usage(email: str = Depends(member)):
    """Today's use and the last 7 days of SMS and email, for each of the member's apps."""
    now = datetime.now(UTC)
    today = now.date().isoformat()
    days = [(now - timedelta(days=n)).date().isoformat() for n in range(6, -1, -1)]

    def per_day(table: str, amount: str, app_id: str) -> list[int]:
        rows = db.execute(f"select substr(created_at, 1, 10) d, {amount} n from {table}"  # noqa: S608 fixed names
                          " where app_id = ? and ok = 1 and created_at >= ? group by d", (app_id, days[0])).fetchall()
        got = {r["d"]: r["n"] for r in rows}
        return [got.get(d, 0) for d in days]

    apps = apps_of(email)
    return {"limits": limits(), "days": days,
            "apps": [{"id": a["id"], "name": a["name"], **usage_of(a["id"], today),
                      "sms_daily": per_day("sms", "count(*)", a["id"]),
                      "email_daily": per_day("emails", "sum(recipients)", a["id"])} for a in apps]}


@app.get("/api/apps/{app_id}/activity")
async def activity(app_id: str, mine: sqlite3.Row = Depends(my_app)):
    """What the app has sent and stored, newest first."""
    today = datetime.now(UTC).date().isoformat()
    sms_rows = db.execute("select msisdn, ok, created_at from sms where app_id = ? order by created_at desc, rowid desc limit 20",
                          (app_id,)).fetchall()
    mail_rows = db.execute("select recipients, ok, created_at from emails where app_id = ?"
                           " order by created_at desc, rowid desc limit 20", (app_id,)).fetchall()
    file_rows = db.execute("select * from files where app_id = ? order by created_at desc", (app_id,)).fetchall()
    pay_rows = db.execute("select * from payments where app_id = ? order by created_at desc, rowid desc limit 20",
                          (app_id,)).fetchall()
    return {"usage": usage_of(app_id, today), "limits": limits(),
            "sms": [{"to": short_number(r["msisdn"]), "ok": bool(r["ok"]), "at": r["created_at"]} for r in sms_rows],
            "emails": [{"recipients": r["recipients"], "ok": bool(r["ok"]), "at": r["created_at"]} for r in mail_rows],
            "files": [file_out(r) for r in file_rows],
            "payments": [{k: r[k] for k in ("reference", "amount", "status")} | {"livemode": bool(r["livemode"]),
                         "at": r["created_at"]} for r in pay_rows]}


def owned(app_id: str, secret: str) -> sqlite3.Row:
    """For calls from a team's backend, which carry the app's secret."""
    a = get_app(app_id)
    if a is None or not hmac.compare_digest(a["secret"].encode(), secret.encode()):
        raise HTTPException(404, "No app with that ID and secret")
    if not active(a):
        raise HTTPException(403, "This app's owner is no longer on the class list")
    return a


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
    if not a["sms"]:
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


async def vms_send(payload: dict, headers: dict | None = None) -> tuple[bool, int | None, dict]:
    """(accepted, status, answer). Never raises: status is None when VMS couldn't be reached."""
    try:
        r = await client.post(f"{VMS_API_URL}/emails", json=payload, timeout=15,
                              headers={"Authorization": f"Bearer {VMS_API_KEY}", **(headers or {})})
        data = r.json()
    except (httpx.HTTPError, ValueError):
        return False, None, {}
    return r.status_code in (200, 201, 202), r.status_code, data if isinstance(data, dict) else {}


@app.post("/api/apps/{app_id}/email")
async def send_email(app_id: str, body: EmailIn, x_app_secret: str = Header(),
                     idempotency_key: str | None = Header(None, max_length=100)):
    a = owned(app_id, x_app_secret)
    if not a["email"]:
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
    # VMS returns the first result for a repeat, so retries don't send twice
    headers = {"Idempotency-Key": f"{app_id}:{idempotency_key}"} if idempotency_key else {}
    ok, status, data = await vms_send(payload, headers)
    db.execute("insert into emails(app_id, recipients, ok, email_id, created_at) values (?,?,?,?,?)",
               (app_id, len(to), int(ok), data.get("id") if ok else None,
                datetime.now(UTC).isoformat(timespec="seconds")))
    if not ok:
        log.warning("email for app %s failed: vms status %r", app_id, status)
        err = data.get("error")
        msg = err.get("message") if isinstance(err, dict) else None
        if status in (400, 404, 409, 422) and msg:  # their request was wrong; tell them why
            raise HTTPException(422, f"Email provider refused it: {msg}")
        raise HTTPException(502, "Email provider rejected the message")
    return {"sent": True, "id": data.get("id"), "recipients": data.get("recipients", []),
            "remaining_today": EMAIL_DAILY_LIMIT - sent - len(to)}


# ---------- Payments (Votex365 partner API) ----------
# The kit holds one Votex key. Each app's reference goes to Votex as "<app_id>-<reference>", so
# apps can't clash or see each other's payments. Votex tells us when a payment settles; we pass
# that on to the app's notify_url, signed with the app's secret like USSD requests.
# With a vxp_test_ key the checkout is simulated (Pay and Fail buttons) and no money moves.

class PaymentIn(BaseModel):
    amount: float = Field(gt=0, le=10_000)  # GHS
    description: str = Field(min_length=1, max_length=200)
    reference: str = Field(min_length=1, max_length=90, pattern=r"^[A-Za-z0-9._:-]+$")  # the app's order id
    return_url: str = Field(max_length=500)
    cancel_url: str | None = Field(None, max_length=500)
    notify_url: str | None = Field(None, max_length=300)  # where we POST the result
    customer: dict[str, str] | None = None  # name, phone, email
    metadata: dict | None = None


def payment_out(r: sqlite3.Row, extra: dict | None = None) -> dict:
    return {"id": r["id"], "reference": r["reference"], "amount": r["amount"], "currency": "GHS",
            "status": r["status"], "livemode": bool(r["livemode"]), "metadata": json.loads(r["metadata"] or "null"),
            "created_at": r["created_at"], "paid_at": r["paid_at"]} | (extra or {})


def payments_app(app_id: str, secret: str) -> sqlite3.Row:
    a = owned(app_id, secret)
    if not a["payments"]:
        raise HTTPException(403, "Payments aren't switched on for this app")
    if not PAYMENT_API_KEY or not PAYMENT_WEBHOOK_SECRET:
        raise HTTPException(503, "Payments are not set up on the gateway")
    return a


async def votex(method: str, path: str, **kw) -> tuple[int | None, dict]:
    """(status, answer). Status is None when Votex couldn't be reached."""
    try:
        r = await client.request(method, f"{PAYMENT_API_URL}{path}", timeout=20,
                                 headers={"Authorization": f"Bearer {PAYMENT_API_KEY}"}, **kw)
        data = r.json()
    except (httpx.HTTPError, ValueError):
        return None, {}
    return r.status_code, data if isinstance(data, dict) else {"detail": data}


def settle(row: sqlite3.Row, status: str, paid_at: str | None) -> sqlite3.Row:
    """Paid is final: a late 'failed' never undoes it."""
    if row["status"] != "paid" and status in ("pending", "paid", "failed"):
        db.execute("update payments set status = ?, paid_at = ? where id = ?", (status, paid_at, row["id"]))
    return db.execute("select * from payments where id = ?", (row["id"],)).fetchone()


@app.post("/api/apps/{app_id}/payments")
async def create_payment(app_id: str, body: PaymentIn, response: Response, x_app_secret: str = Header()):
    payments_app(app_id, x_app_secret)
    if round(body.amount, 2) != body.amount:
        raise HTTPException(422, "amount can have at most 2 decimal places")
    for u in (body.return_url, body.cancel_url):
        if u and urlparse(u).scheme not in ("https", "http"):
            raise HTTPException(422, "return_url and cancel_url must be web addresses")
    if body.notify_url:
        try:
            await check_url(body.notify_url)
        except ValueError as e:
            raise HTTPException(422, f"notify_url: {e}") from None
    payload = body.model_dump(exclude={"notify_url"}, exclude_none=True) | {"reference": f"{app_id}-{body.reference}"}
    status, data = await votex("POST", "/payments", json=payload)
    if status not in (200, 201) or "id" not in data:
        log.warning("payment for app %s failed: votex status %r", app_id, status)
        d = data.get("detail")
        msg = d.get("message") if isinstance(d, dict) else None
        if status == 409:
            raise HTTPException(409, "That reference is already paid, or was used with a different amount")
        if status == 422:
            raise HTTPException(422, msg or f"Payment provider refused it: {d}")
        raise HTTPException(502, "Payment provider failed. Retry with the same reference")
    # Same reference again while pending: Votex returns the same payment, so this updates in place
    db.execute("insert into payments(id, app_id, reference, amount, status, livemode, notify_url, metadata, created_at,"
               " paid_at) values (?,?,?,?,?,?,?,?,?,?) on conflict(id) do update set notify_url = excluded.notify_url",
               (data["id"], app_id, body.reference, body.amount, data.get("status", "pending"),
                int(bool(data.get("livemode"))), body.notify_url, json.dumps(body.metadata) if body.metadata else None,
                datetime.now(UTC).isoformat(timespec="seconds"), data.get("paid_at")))
    response.status_code = status
    row = db.execute("select * from payments where id = ?", (data["id"],)).fetchone()
    return payment_out(row, {"checkout_url": data.get("checkout_url")})


@app.get("/api/apps/{app_id}/payments/{reference}")
async def get_payment(app_id: str, reference: str, x_app_secret: str = Header()):
    """For when the customer comes back: asks Votex again if we haven't heard it's paid."""
    payments_app(app_id, x_app_secret)
    row = db.execute("select * from payments where app_id = ? and reference = ? order by created_at desc limit 1",
                     (app_id, reference)).fetchone()
    if row is None:
        raise HTTPException(404, "No payment with that reference")
    if row["status"] != "paid":
        status, data = await votex("GET", f"/payments/{row['id']}")
        if status == 200:
            row = settle(row, data.get("status", ""), data.get("paid_at"))
    return payment_out(row)


@app.post("/api/payments/webhook")
async def payment_webhook(request: Request):
    """Votex calls this when a payment settles. A non-2xx answer makes Votex retry every ~5 minutes, 5 times."""
    if not PAYMENT_WEBHOOK_SECRET:
        raise HTTPException(503, "Payments are not set up on the gateway")
    body = await request.body()
    ts = request.headers.get("x-votex-webhook-timestamp", "")
    good = ts.isdigit() and abs(time.time() - int(ts)) <= 300 and hmac.compare_digest(
        sign(PAYMENT_WEBHOOK_SECRET.encode(), ts, body), request.headers.get("x-votex-webhook-signature", ""))
    if not good:
        raise HTTPException(401, "Bad signature")
    try:
        event = json.loads(body)
        data = event["data"]
        pid, amount = str(data["id"]), float(data["amount"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, "Not a payment event") from None
    row = db.execute("select * from payments where id = ?", (pid,)).fetchone()
    if row is None:  # not made through the kit (or we lost it before saving): nothing to do
        log.info("webhook for unknown payment %s", pid)
        return {"ok": True}
    if abs(amount - row["amount"]) > 0.005:
        log.warning("webhook amount %s doesn't match payment %s (%s); ignored", amount, pid, row["amount"])
        return {"ok": True}
    row = settle(row, str(data.get("status", "")), data.get("paid_at"))
    a = get_app(row["app_id"])
    if not row["notify_url"] or a is None or not active(a):
        return {"ok": True}
    out = json.dumps({"event": event.get("event"), "livemode": bool(row["livemode"]), "data": payment_out(row)}).encode()
    ts, started = str(int(time.time())), time.monotonic()
    status = 0
    try:
        await check_url(row["notify_url"])
        r = await client.post(row["notify_url"], content=out, timeout=10, headers={
            "Content-Type": "application/json", "X-Kit-Timestamp": ts,
            "X-Kit-Signature": sign(a["secret"].encode(), ts, out)})
        status = r.status_code
    except (httpx.HTTPError, ValueError) as e:
        log.warning("payment notify for app %s failed: %s", a["id"], type(e).__name__)
    record(a["id"], "payments", "POST", "notify " + urlparse(row["notify_url"]).netloc, status, started,
           None if 200 <= status < 300 else "Your notify_url didn't answer 2xx; we'll try again in about 5 minutes")
    if not 200 <= status < 300:
        raise HTTPException(502, "The app didn't take the notification")  # Votex retries
    return {"ok": True}


# ---------- Storage (Cloudflare R2, S3 API) ----------
# Each app gets its own folder, toolkit/<app_id>/, in the shared bucket, and a size quota.
# Files go through the gateway on upload (so we can enforce size and quota) and come back
# as short-lived signed links, so downloads never pass through this server.

s3 = boto3.client("s3", endpoint_url=R2_ENDPOINT or None, region_name="auto",
                  aws_access_key_id=R2_ACCESS_KEY_ID or None, aws_secret_access_key=R2_SECRET_ACCESS_KEY or None)
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}(/[A-Za-z0-9][A-Za-z0-9._-]{0,99}){0,4}")


def storage_app(app_id: str, secret: str, name: str | None = None) -> sqlite3.Row:
    a = owned(app_id, secret)
    if not a["storage"]:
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
# The portal is a React app built into static/app (see web/). Every page path returns its
# index.html and the app picks the page; API and USSD paths are never caught here.

PORTAL = HERE / "static" / "app" / "index.html"
PAGE_PATHS = re.compile(r"(sign-in|docs|console)(/[\w/-]*)?")


def portal_page() -> Response:
    if not PORTAL.exists():  # the image always has it; a bare checkout needs `npm run build` in web/
        return JSONResponse({"detail": "The portal isn't built. Run npm run build in web/"}, 503)
    return FileResponse(PORTAL, headers={"Cache-Control": "no-cache"})


@app.get("/")
async def portal():
    return portal_page()


@app.get("/simulator")
async def simulator_redirect():
    return RedirectResponse("/#simulator")


@app.get("/agent.md")
async def agent_prompt():
    return FileResponse(HERE / "static" / "agent.md", media_type="text/markdown; charset=utf-8")


@app.get("/api/info")
async def info():
    return {"service_code": SERVICE_CODE, "menu": root_menu(), "limits": limits(),
            "services": {"sms": bool(NALO_SMS_API_KEY and NALO_SMS_SENDER_ID),
                         "storage": bool(R2_ENDPOINT and R2_BUCKET and R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY),
                         "email": bool(VMS_API_KEY and EMAIL_DOMAINS),
                         "payments": bool(PAYMENT_API_KEY and PAYMENT_WEBHOOK_SECRET),
                         "sign_in": bool(VMS_API_KEY and EMAIL_DOMAINS and MEMBERS),
                         "compute": bool(COMPUTE_URL and COMPUTE_KEY)},
            "payments_live": PAYMENT_API_KEY.startswith("vxp_live_"), "max_apps": APPS_PER_MEMBER}


@app.get("/health")
async def health():
    return {"status": "ok", "apps": len(live_apps())}


@app.api_route("/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"])
async def portal_pages(path: str, request: Request):
    """Unknown paths stay 404 for every method, so this catch-all never hides a mistyped API call."""
    if request.method not in ("GET", "HEAD") or path.startswith(("api/", "static/", "ussd/", "simulator/")) or ".." in path:
        raise HTTPException(404, "Not found")
    page = portal_page()
    if not PAGE_PATHS.fullmatch(path):
        page.status_code = 404  # still the portal, so people see its own "nothing here" page
    return page
