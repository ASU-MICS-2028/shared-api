import asyncio
import json
import os
import tempfile
from pathlib import Path

import httpx
import pytest

os.environ.update(
    DB_PATH=str(Path(tempfile.mkdtemp()) / "test.db"), ALLOW_PRIVATE_URLS="1",
    SERVICE_CODE="*920*260#", NALO_PATH_TOKEN="tok",
    CLASS_MEMBERS="Ama\tama@school.example*\tama@home.example\nKofi kofi@school.example",
    NALO_SMS_API_KEY="key", NALO_SMS_SENDER_ID="Class", SMS_DAILY_LIMIT="2",
    R2_ENDPOINT="https://r2.example", R2_BUCKET="b", R2_ACCESS_KEY_ID="k", R2_SECRET_ACCESS_KEY="s",
    STORAGE_QUOTA_MB="1", VMS_API_KEY="vk", EMAIL_DOMAINS="asumics.online", EMAIL_DAILY_LIMIT="3",
    PAYMENT_API_KEY="vxp_test_k", PAYMENT_WEBHOOK_SIGNING_SECRET="whsec_t",
)

from fastapi.testclient import TestClient  # noqa: E402

from gateway import main  # noqa: E402

calls = []


votex_payments = {}


def fake_votex(request: httpx.Request) -> httpx.Response:
    """Votex partner API: idempotent on reference, 409 on a reused one with a new amount."""
    calls.append((request, json.loads(request.content) if request.content else None))
    if request.method == "GET":
        p = votex_payments.get(request.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, json=p) if p else httpx.Response(404, json={"detail": {"code": "not_found"}})
    body = json.loads(request.content)
    if body["description"] == "boom":
        return httpx.Response(502, json={"detail": {"code": "provider_error", "message": "x"}})
    same = next((p for p in votex_payments.values() if p["reference"] == body["reference"]), None)
    if same:
        if same["amount"] != body["amount"] or same["status"] == "paid":
            return httpx.Response(409, json={"detail": {"code": "reference_conflict", "message": "x"}})
        return httpx.Response(200, json=same)
    p = {"id": f"P{len(votex_payments) + 1}", "reference": body["reference"], "status": "pending",
         "amount": body["amount"], "currency": "GHS", "livemode": False, "paid_at": None,
         "checkout_url": f"https://pay.example/{len(votex_payments) + 1}"}
    votex_payments[p["id"]] = p
    return httpx.Response(201, json=p)


def fake_app(request: httpx.Request) -> httpx.Response:
    if request.url.host == "utilities.votex365.com":
        return fake_votex(request)
    if request.url.host == "at":
        form = dict(x.split("=", 1) for x in request.content.decode().split("&"))
        form = {k: v.replace("%2A", "*").replace("%23", "#") for k, v in form.items()}
        calls.append((request, form))
        return httpx.Response(200, text="END Done" if form["text"] == "1*2" else f"CON at={form['text']}")
    body = json.loads(request.content)
    calls.append((request, body))
    if request.url.host == "sms.nalosolutions.com":
        bad = body["message"] == "fail"
        return httpx.Response(200, json={"status": "1025" if bad else "1701", "job_id": "J1"})
    if request.url.host == "vms-api.votex365.com":
        if "bad@x.com" in body["to"]:
            return httpx.Response(422, json={"error": {"message": "bad@x.com has bounced before"}})
        if "down@x.com" in body["to"]:
            return httpx.Response(500)
        return httpx.Response(202, json={"id": "E1", "credits_remaining": 9,
                                         "recipients": [{"address": t, "status": "sent"} for t in body["to"]]})
    if request.url.host == "down":
        return httpx.Response(500)
    if request.url.host == "shop":
        return httpx.Response(200)
    if request.url.host == "nalo":
        return httpx.Response(200, json={"MSG": f"N {body['USERDATA']}", "MSGTYPE": body["USERDATA"] != "9"})
    if body["path"] == ["9"]:
        return httpx.Response(200, json={"message": "Bye", "end": True})
    return httpx.Response(200, json={"message": f"AC path={body['path']}"})


main.client = httpx.AsyncClient(transport=httpx.MockTransport(fake_app))


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[Key] = (Body, ContentType)

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

    def delete_objects(self, Bucket, Delete):
        for o in Delete["Objects"]:
            self.objects.pop(o["Key"], None)

    def generate_presigned_url(self, op, Params, ExpiresIn):
        return f"https://signed.example/{Params['Key']}?exp={ExpiresIn}"


main.s3 = FakeS3()
c = TestClient(main.app, base_url="https://kit.example")  # a backend with no login
AMA, KOFI = "ama@school.example", "kofi@school.example"


def sign_in(address):
    """Ask for a code, read it from the email, and return a signed-in browser."""
    main.codes.pop(address, None)
    b = TestClient(main.app, base_url="https://kit.example")
    assert b.post("/api/login", json={"email": address}).status_code == 202
    code = calls[-1][1]["subject"][:6]
    assert b.post("/api/login/verify", json={"email": address, "code": code}).status_code == 200
    return b


def register(name, host, fmt="gateway", option=None, sms=False):
    r = me.post("/api/apps", json={"name": name, "url": f"http://{host}/ussd", "format": fmt, "option": option, "sms": sms})
    assert r.status_code == 201, r.text
    return r.json()


def switch(app, **changes):
    r = me.patch(f"/api/apps/{app['id']}", json=changes)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(autouse=True)
def reset():
    main.db.execute("delete from apps")
    main.db.execute("delete from sms")
    main.db.execute("delete from files")
    main.db.execute("delete from emails")
    main.db.execute("delete from requests")
    main.db.execute("delete from payments")
    votex_payments.clear()
    main.db.execute("delete from logins")
    main.codes.clear()
    main.s3.objects.clear()
    main.sessions.clear()
    global me, AC, AT, NL, DOWN, SANDBOX
    me = sign_in(AMA)
    calls.clear()
    AC = register("AutoCare", "autocare", option="0", sms=True)
    DOWN = register("Air Quality Watch", "down", option="1")
    AT = register("AgroConnect", "at", "africastalking", option="3", sms=True)
    NL = register("Legacy", "nalo", "nalo", option="4")
    SANDBOX = register("Sandboxed", "autocare")


def nalo(text, new=False, sid="S1"):
    r = c.post("/ussd/nalo/tok", json={"USERID": "U", "MSISDN": "233201", "USERDATA": text,
                                       "MSGTYPE": new, "SESSIONID": sid})
    assert r.status_code == 200, r.text
    return r.json()


def test_root_menu_lists_live_apps_only():
    r = nalo("*920*260#", new=True)
    assert r["MSGTYPE"] is True
    assert "0. AutoCare" in r["MSG"] and "1. Air Quality Watch" in r["MSG"]
    assert "Sandboxed" not in r["MSG"]


def test_pick_app_then_forward_path_signed():
    nalo("*920*260#", new=True)
    assert nalo("0")["MSG"] == "AC path=[]"
    assert nalo("3")["MSG"] == "AC path=['3']"
    req, body = calls[-1]
    assert body["input"] == "3" and body["phone"] == "233201" and body["simulated"] is False
    ts = req.headers["X-USSD-Timestamp"]
    assert req.headers["X-USSD-Signature"] == main.sign(AC["secret"].encode(), ts, req.content)


def test_app_ending_session_closes_it():
    nalo("*920*260#", new=True)
    nalo("0")
    assert nalo("9") == {"USERID": "U", "MSISDN": "233201", "MSG": "Bye", "MSGTYPE": False}
    assert not main.sessions


def test_direct_dial_into_app():
    assert nalo("*920*260*0*4#", new=True)["MSG"] == "AC path=['4']"


def test_real_nalo_first_request_has_no_hash():
    # captured from a live dial on 2026-12-10: USERDATA='*920*260', MSGTYPE=True
    assert "0. AutoCare" in nalo("*920*260", new=True)["MSG"]
    assert nalo("*920*260*0", new=True, sid="S2")["MSG"] == "AC path=[]"


def test_invalid_choice_and_failing_app():
    nalo("*920*260#", new=True)
    assert nalo("7")["MSG"].startswith("Invalid choice.")
    r = nalo("1")
    assert r["MSGTYPE"] is False and "not available" in r["MSG"]


def test_wrong_token_is_404():
    assert c.post("/ussd/nalo/nope", json={}).status_code == 404


def test_africastalking_app_gets_cumulative_text():
    nalo("*920*260#", new=True)
    assert nalo("3")["MSG"] == "at="
    assert nalo("1")["MSG"] == "at=1"
    r = nalo("2")
    assert r["MSG"] == "Done" and r["MSGTYPE"] is False
    assert calls[-1][1]["serviceCode"] == "*920*260#"


def test_nalo_app_gets_latest_input():
    assert nalo("*920*260*4#", new=True)["MSG"] == "N *920*260#"
    assert calls[-1][1]["MSGTYPE"] is True
    assert nalo("5")["MSG"] == "N 5" and calls[-1][1]["MSGTYPE"] is False
    assert nalo("9")["MSGTYPE"] is False


def test_simulator_reaches_sandbox_app_by_id():
    c.post("/simulator/ussd", json={"session_id": "x", "new": True, "app_id": SANDBOX["id"]})
    r = c.post("/simulator/ussd", json={"session_id": "x", "input": "2"}).json()
    assert r == {"message": "AC path=['2']", "end": False}
    assert calls[-1][1]["simulated"] is True
    assert calls[-1][0].headers["X-USSD-Simulated"] == "1"


def test_sign_in_is_for_the_class_list_only():
    b = TestClient(main.app, base_url="https://kit.example")
    r = b.post("/api/login", json={"email": "stranger@x.com"})
    listed = b.post("/api/login", json={"email": " Kofi@School.example "})
    assert (r.status_code, r.json()) == (listed.status_code, listed.json())  # doesn't give the list away
    assert [x["to"] for _, x in calls] == [[KOFI]]
    code = calls[-1][1]["subject"][:6]
    assert b.post("/api/login", json={"email": KOFI}).status_code == 202 and len(calls) == 1  # a minute between codes
    assert b.post("/api/login/verify", json={"email": "stranger@x.com", "code": code}).status_code == 401
    assert b.get("/api/me").status_code == 401
    assert b.post("/api/login/verify", json={"email": KOFI, "code": code}).status_code == 200
    assert b.get("/api/me").json()["apps"] == []
    again = {"email": KOFI, "code": code}
    assert b.post("/api/login/verify", json=again).status_code == 401  # a code works once
    b.post("/api/logout")
    assert b.get("/api/me").status_code == 401


def test_codes_expire_and_run_out_of_tries(monkeypatch):
    def ask():
        main.codes.clear()
        c.post("/api/login", json={"email": KOFI})
        return {"email": KOFI, "code": calls[-1][1]["subject"][:6]}
    right = ask()
    wrong = right | {"code": f"{(int(right['code']) + 1) % 10**6:06}"}
    for _ in range(main.CODE_TRIES):
        assert c.post("/api/login/verify", json=wrong).status_code == 401
    assert c.post("/api/login/verify", json=right).status_code == 401
    right, later = ask(), main.time.monotonic() + main.CODE_TTL + 1
    monkeypatch.setattr(main.time, "monotonic", lambda: later)
    assert c.post("/api/login/verify", json=right).status_code == 401


def test_codes_an_hour_are_capped(monkeypatch):
    now = main.time.monotonic()
    for i in range(10):
        monkeypatch.setattr(main.time, "monotonic", lambda i=i: now + i * (main.CODE_WAIT + 1))
        c.post("/api/login", json={"email": KOFI})
    assert len(calls) == main.CODES_PER_HOUR


def test_members_see_and_change_only_their_own_apps():
    body = {"name": "X app", "url": "http://nalo/ussd"}
    assert c.post("/api/apps", json=body).status_code == 401
    url, kofi = f"/api/apps/{SANDBOX['id']}", sign_in(KOFI)
    assert kofi.get("/api/me").json()["apps"] == [] and kofi.patch(url, json={"sms": True}).status_code == 404
    assert c.patch(url, json={"sms": True}, headers={"X-App-Secret": SANDBOX["secret"]}).status_code == 401
    home = sign_in("ama@home.example").get("/api/me").json()  # her other address, same apps
    assert SANDBOX["secret"] in [a["secret"] for a in home["apps"]]
    r = switch(SANDBOX, url="http://nalo/ussd", format="nalo")
    assert (r["name"], r["format"], r["secret"]) == ("Sandboxed", "nalo", SANDBOX["secret"])
    assert me.patch(url, json={"format": "soap"}).status_code == 422
    assert me.post("/api/apps", json=body).status_code == 409  # five each


def test_a_leaked_secret_can_be_replaced():
    url = f"/api/apps/{AC['id']}/secret"
    assert c.post(url, headers={"X-App-Secret": AC["secret"]}).status_code == 401  # whoever has the leak can't do it
    assert sign_in(KOFI).post(url).status_code == 404
    new = me.post(url).json()["secret"]
    assert sms(AC).status_code == 404 and sms(AC, secret=new).status_code == 200
    nalo("*920*260*0", new=True)  # USSD requests are signed with the new one too
    req, _ = calls[-1]
    assert req.headers["X-USSD-Signature"] == main.sign(new.encode(), req.headers["X-USSD-Timestamp"], req.content)


def test_menu_numbers_are_unique_and_need_an_endpoint():
    url = f"/api/apps/{SANDBOX['id']}"
    r = me.patch(url, json={"option": "0"})
    assert r.status_code == 409 and "AutoCare" in r.json()["detail"]
    assert me.patch(url, json={"option": "007"}).status_code == 422
    assert me.patch(url, json={"option": "5", "url": ""}).status_code == 422
    switch(AC, option=None)
    assert "AutoCare" not in nalo("*920*260#", new=True)["MSG"]
    switch(SANDBOX, option="0")
    assert "0. Sandboxed" in nalo("*920*260#", new=True)["MSG"]


def test_leaving_the_class_list_switches_everything_off(monkeypatch):
    kofi = sign_in(KOFI)
    monkeypatch.setattr(main, "MEMBERS", main.parse_members(KOFI))
    assert me.get("/api/me").status_code == 401
    assert sms(AC).status_code == 403
    assert "AutoCare" not in nalo("*920*260#", new=True)["MSG"]
    body = {"name": "Kofi's app", "url": "http://nalo/ussd", "option": "0"}
    assert kofi.post("/api/apps", json=body).status_code == 201  # the number is free again


def test_other_sites_cannot_act_as_a_signed_in_member():
    url = f"/api/apps/{SANDBOX['id']}"
    for origin in ("https://other.example", "https://kit.example.evil.com", "null"):
        assert me.patch(url, json={"sms": True}, headers={"Origin": origin}).status_code == 403
    assert me.patch(url, json={"sms": True}, headers={"Origin": "https://kit.example"}).status_code == 200


def test_class_list_survives_a_flattened_line_break():
    got = main.parse_members("Ama ama@x.com\\nKofi kofi@x.com; Esi esi@x.com* Esi@y.com")
    assert got["kofi@x.com"] == {"kofi@x.com"} and got["esi@x.com"] == {"esi@x.com", "esi@y.com"} and len(got) == 4
    assert main.parse_members(" ".join(f"p{i}@x.com" for i in range(16))) == {}  # never one shared account


def test_private_urls_refused(monkeypatch):
    monkeypatch.setattr(main, "ALLOW_PRIVATE_URLS", False)
    for url in ("http://example.com/ussd", "https://127.0.0.1/ussd", "https://10.0.0.5/ussd", "https://[::1]/x"):
        with pytest.raises(ValueError):
            asyncio.run(main.check_url(url))
    r = me.post("/api/apps", json={"name": "Evil", "url": "https://169.254.169.254/"})
    assert r.status_code == 422


def test_pages_and_agent_prompt(monkeypatch, tmp_path):
    page = tmp_path / "index.html"
    page.write_text("<div id=root></div>")
    monkeypatch.setattr(main, "PORTAL", page)
    for path in ("/", "/sign-in", "/docs", "/console", "/console/apps/abc123/ussd"):
        r = c.get(path)
        assert r.status_code == 200 and "root" in r.text, path
    for path in ("/nope", "/.env", "/console/../etc/passwd"):  # the portal's own 404 page, with a 404 status
        r = c.get(path)
        assert r.status_code == 404 and "root" in r.text, path
    for path in ("/api/nope", "/static/nope"):
        r = c.get(path)
        assert r.status_code == 404 and "root" not in r.text, path
    assert c.post("/nope").status_code == 404
    r = c.get("/agent.md")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert "X-USSD-Signature" in r.text


def test_portal_not_built_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "PORTAL", tmp_path / "missing.html")
    assert c.get("/").status_code == 503


def test_info_lists_limits_and_services():
    info = c.get("/api/info").json()
    assert info["limits"]["sms_daily"] == 2 and info["limits"]["storage_bytes"] == 1_000_000
    assert info["services"] == {"sms": True, "storage": True, "email": True, "payments": True, "sign_in": True,
                                "compute": False}
    assert info["max_apps"] == main.APPS_PER_MEMBER


def test_usage_and_activity_show_only_your_own_apps():
    assert c.get("/api/usage").status_code == 401  # signed out
    sms(AC)
    sms(AC, message="fail")
    switch(AC, storage=True, email=True)
    files(AC, "put", "a.txt", content=b"hello", headers={"Content-Type": "text/plain"})
    email(AC, to=["a@x.com", "b@x.com"])
    u = me.get("/api/usage").json()
    ac = next(a for a in u["apps"] if a["id"] == AC["id"])
    assert (ac["sms_today"], ac["emails_today"], ac["files"], ac["storage_bytes"]) == (1, 2, 1, 5)
    assert len(u["days"]) == 7 and ac["sms_daily"][-1] == 1 and ac["email_daily"][-1] == 2
    a = me.get(f"/api/apps/{AC['id']}/activity").json()
    assert [s["ok"] for s in a["sms"]] == [False, True] and a["sms"][0]["to"] == "+233 24 ••• 567"
    assert a["emails"][0]["recipients"] == 2 and a["files"][0]["name"] == "a.txt"
    kofi = sign_in(KOFI)
    assert kofi.get(f"/api/apps/{AC['id']}/activity").status_code == 404
    assert kofi.get("/api/usage").json()["apps"] == []


def sms(app, to="024 123 4567", message="Your code is 1234", secret=None):
    return c.post(f"/api/apps/{app['id']}/sms", json={"to": to, "message": message},
                  headers={"X-App-Secret": secret or app["secret"]})


def test_sms_sends_through_nalo_with_daily_limit():
    r = sms(AC)
    assert r.status_code == 200 and r.json() == {"sent": True, "job_id": "J1", "remaining_today": 1}
    assert calls[-1][1] == {"key": "key", "msisdn": "233241234567", "message": "Your code is 1234", "sender_id": "Class"}
    assert sms(AC, message="fail").status_code == 502  # failed sends don't count
    assert sms(AC, to="+233241234567").status_code == 200
    assert sms(AC).status_code == 429
    assert sms(AT).status_code == 200  # limit is per app


def test_sms_needs_secret_ghana_number_and_switch():
    assert sms(AC, secret="wrong").status_code == 404
    assert sms(AC, to="+44 7700 900123").status_code == 422
    assert sms(NL).status_code == 403  # live on the menu, but SMS not switched on
    assert not any(r.url.host == "sms.nalosolutions.com" for r, _ in calls)


def test_sms_switch_is_separate_from_the_menu():
    assert sms(SANDBOX).status_code == 403
    switch(SANDBOX, sms=True)
    assert sms(SANDBOX).status_code == 200  # SMS-only app, no menu slot needed
    assert "Sandboxed" not in nalo("*920*260#", new=True)["MSG"]
    switch(SANDBOX, sms=False)
    assert sms(SANDBOX).status_code == 403


def files(app, method="get", name="", secret=None, **kw):
    path = f"/api/apps/{app['id']}/files" + (f"/{name}" if name else "")
    return c.request(method, path, headers={"X-App-Secret": secret or app["secret"], **kw.pop("headers", {})}, **kw)


def test_storage_upload_list_link_delete():
    assert files(AC).status_code == 403  # not switched on yet
    switch(AC, storage=True)
    r = files(AC, "put", "receipts/r1.pdf", content=b"%PDF", headers={"Content-Type": "application/pdf"})
    assert r.status_code == 201 and r.json()["size"] == 4
    assert main.s3.objects[f"toolkit/{AC['id']}/receipts/r1.pdf"] == (b"%PDF", "application/pdf")
    listing = files(AC).json()
    assert [f["name"] for f in listing["files"]] == ["receipts/r1.pdf"] and listing["used_bytes"] == 4
    link = files(AC, name="receipts/r1.pdf").json()
    assert link["url"].startswith(f"https://signed.example/toolkit/{AC['id']}/") and link["expires_in"] == 900
    assert files(AC, "delete", "receipts/r1.pdf").status_code == 204
    assert files(AC, name="receipts/r1.pdf").status_code == 404 and not main.s3.objects


def test_storage_is_private_bounded_and_named_safely():
    switch(AC, storage=True)
    assert files(AC, "put", "a.txt", content=b"x", secret="wrong").status_code == 404
    assert files(AT, "put", "a.txt", content=b"x").status_code == 403  # another app, switch off
    for bad in ("../x", "a/../../b", ".hidden", "a b.txt"):
        assert files(AC, "put", bad, content=b"x").status_code in (404, 422), bad
    assert files(AC, "put", "big.bin", content=b"x" * 600_000).status_code == 201
    assert files(AC, "put", "big2.bin", content=b"x" * 600_000).status_code == 507  # 1 MB quota
    assert files(AC, "put", "big.bin", content=b"x" * 900_000).status_code == 201  # replacing doesn't double count
    switch(AC, storage=False)
    assert files(AC).status_code == 403


def email(app, secret=None, headers=None, **kw):
    body = {"to": "ama@example.com", "subject": "Your receipt", "html": "<p>Thanks, Ama.</p>"} | kw
    return c.post(f"/api/apps/{app['id']}/email", json=body,
                  headers={"X-App-Secret": secret or app["secret"], **(headers or {})})


def test_email_sends_through_vms_with_daily_limit():
    assert email(AC).status_code == 403  # not switched on yet
    switch(AC, email=True)
    r = email(AC, from_name="AutoCare Receipts", from_email="Orders@asumics.online", text="Thanks, Ama.",
              headers={"Idempotency-Key": "order-1042"})
    assert r.status_code == 200, r.text
    assert r.json() == {"sent": True, "id": "E1", "recipients": [{"address": "ama@example.com", "status": "sent"}],
                        "remaining_today": 2}
    req, body = calls[-1]
    assert req.headers["Authorization"] == "Bearer vk" and req.headers["Idempotency-Key"] == f"{AC['id']}:order-1042"
    assert body == {"from": "AutoCare Receipts <orders@asumics.online>", "to": ["ama@example.com"],
                    "subject": "Your receipt", "html": "<p>Thanks, Ama.</p>", "text": "Thanks, Ama."}
    email(AC)
    assert calls[-1][1]["from"] == "AutoCare <no-reply@asumics.online>"  # defaults: app name, no-reply@
    assert email(AC, to="down@x.com").status_code == 502  # failed sends don't count
    assert email(AC, to=["a@x.com", "b@x.com"]).status_code == 429  # 2 sent + 2 recipients > 3
    assert email(AC, to="a@x.com").status_code == 200


def test_email_checks_sender_recipients_and_owner():
    switch(AC, email=True)
    assert email(AC, secret="wrong").status_code == 404
    assert email(AT).status_code == 403  # another app, switch off
    for bad in ({"from_email": "ceo@gmail.com"}, {"from_email": "x@asumics.online.evil.com"},
                {"from_name": "Bank <x@y.com>"}, {"from_name": "A\r\nBcc: z@y.com"},
                {"to": "not-an-email"}, {"to": []}, {"to": [f"p{i}@x.com" for i in range(11)]}):
        assert email(AC, **bad).status_code == 422, bad
    r = email(AC, to="bad@x.com")
    assert r.status_code == 422 and "bounced" in r.json()["detail"]
    assert not any(b.get("to") in (["not-an-email"], []) for _, b in calls)


def test_deleting_an_app_removes_its_files_history_and_menu_number():
    switch(AC, storage=True)
    files(AC, "put", "a.txt", content=b"hi")
    sms(AC)
    nalo("*920*260*0#", new=True)
    kofi = sign_in(KOFI)
    assert kofi.delete(f"/api/apps/{AC['id']}").status_code == 404  # not his
    assert c.delete(f"/api/apps/{AC['id']}").status_code == 401  # signed out
    assert me.delete(f"/api/apps/{AC['id']}").status_code == 204
    assert not main.s3.objects and main.get_app(AC["id"]) is None
    for table in ("files", "sms", "requests"):
        assert main.db.execute(f"select count(*) from {table} where app_id = ?", (AC["id"],)).fetchone()[0] == 0
    assert "AutoCare" not in nalo("*920*260#", new=True, sid="S2")["MSG"]
    assert sms(AC).status_code == 404
    assert me.delete(f"/api/apps/{AC['id']}").status_code == 404


def test_logs_show_callbacks_and_backend_calls_with_their_problems(monkeypatch):
    nalo("*920*260*0#", new=True)  # works
    nalo("*920*260*1#", new=True, sid="S2")  # its endpoint answers 500
    sms(AC)
    sms(AC, to="12")  # bad number
    sms(AC, secret="wrong")  # not the owner: never logged
    log = me.get("/api/logs").json()
    assert log["days"] == 14
    rows = [(e["app"], e["kind"], e["status"], e["note"]) for e in log["entries"]]
    assert ("Air Quality Watch", "ussd", 500, "Your endpoint answered 500") in rows
    assert ("AutoCare", "ussd", 200, None) in rows
    assert ("AutoCare", "sms", 422, "to must be a Ghana number, e.g. 0241234567 or 233241234567") in rows
    assert ("AutoCare", "sms", 200, None) in rows and len(rows) == 4
    problems = me.get("/api/logs", params={"problems": "true"}).json()["entries"]
    assert {e["status"] for e in problems} == {500, 422}
    only = me.get("/api/logs", params={"app": AC["id"], "kind": "sms"}).json()["entries"]
    assert [e["status"] for e in only] == [422, 200] and only[0]["path"] == "/sms"
    assert sign_in(KOFI).get("/api/logs", params={"app": AC["id"]}).json()["entries"] == []
    # older than 14 days goes
    main.db.execute("update requests set created_at = '2000-01-01T00:00:00+00:00'")
    assert me.get("/api/logs").json()["entries"] == []


def test_compute_is_passed_through_with_the_member_and_their_app_secret(monkeypatch):
    seen = []

    def fake_compute(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(201, json={"ok": True, "body": json.loads(request.content or b"null")})
    assert me.get("/api/compute/groups").status_code == 503  # not switched on
    monkeypatch.setattr(main, "COMPUTE_URL", "http://compute")
    monkeypatch.setattr(main, "COMPUTE_KEY", "kit")
    monkeypatch.setattr(main, "compute_client", httpx.AsyncClient(transport=httpx.MockTransport(fake_compute)))
    assert c.get("/api/compute/groups").status_code == 401
    r = me.post("/api/compute/stacks", json={"group": "g", "name": "abc", "toolkit_app_id": AC["id"],
                                             "toolkit_app_secret": "forged"})
    assert r.status_code == 201 and r.json()["body"]["toolkit_app_secret"] == AC["secret"]
    assert seen[-1].headers["x-member"] == AMA and seen[-1].headers["authorization"] == "Bearer kit"
    assert me.post("/api/compute/stacks", json={"toolkit_app_id": "ffffffff"}).status_code == 404
    assert me.delete("/api/compute/stacks/a1b2c3d4").status_code == 204
    assert me.get("/api/compute/admin/secrets").status_code == 404
    assert me.get("/api/info").json()["services"]["compute"]


def test_github_linking_goes_through_compute(monkeypatch):
    calls = []

    def fake_compute(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, request.headers["x-member"]))
        if request.url.path == "/github/link":
            return httpx.Response(200, json={"url": "https://github.com/login/oauth/authorize?state=s"})
        body = json.loads(request.content)
        if body["code"] == "good":
            return httpx.Response(200, json={"login": "amacodes", "groups": ["nlp-group-3"]})
        return httpx.Response(400, json={"detail": "That link expired"})
    monkeypatch.setattr(main, "COMPUTE_URL", "http://compute")
    monkeypatch.setattr(main, "COMPUTE_KEY", "kit")
    monkeypatch.setattr(main, "compute_client", httpx.AsyncClient(transport=httpx.MockTransport(fake_compute)))
    r = me.get("/api/github/link", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("https://github.com/login/oauth/authorize")
    r = me.get("/api/github/callback", params={"code": "good", "state": "s"}, follow_redirects=False)
    assert r.headers["location"] == "/console/stacks?linked=amacodes"
    r = me.get("/api/github/callback", params={"code": "bad", "state": "s"}, follow_redirects=False)
    assert r.headers["location"] == "/console/stacks?link_error=That+link+expired"
    r = me.get("/api/github/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert "cancelled" in r.headers["location"]
    assert c.get("/api/github/link", follow_redirects=False).status_code == 401
    assert {x[2] for x in calls} == {AMA}


def test_emails_escape_what_they_are_given_and_say_it_all_in_plain_text():
    from gateway import emails
    for make in emails.SAMPLES.values():
        subject, html, text = make()
        assert subject and "<!DOCTYPE html>" in html and "/static/email/skyline.png" in html
        assert "kit.asumics.online" in text
    _, html, text = emails.lease_ending('<script>alert(1)</script>', "dev", "x.asumics.online", 1, "a1b2c3d4")
    assert "<script>" not in html and "&lt;script&gt;" in html and "1 day " in text
    subject, html, text = emails.sign_in_code("123456")
    assert subject == "123456 is your toolkit sign-in code" and "123456" in html and "123456" in text


def test_sign_in_sends_the_designed_email(monkeypatch):
    sent = []

    async def capture(payload, headers=None):
        sent.append(payload)
        return True, 202, {}
    monkeypatch.setattr(main, "vms_send", capture)
    import asyncio
    asyncio.run(main.send_code("ama@ashesi.edu.gh", "654321"))
    assert sent[0]["subject"] == "654321 is your toolkit sign-in code"
    assert "shared toolkit" in sent[0]["html"] and "654321" in sent[0]["text"]


# ---------- payments ----------

def pay(app, secret=None, **body):
    body = {"amount": 150.0, "description": "Order 1042", "reference": "order-1042",
            "return_url": "https://shop/thanks", "notify_url": "http://shop/paid"} | body
    return c.post(f"/api/apps/{app['id']}/payments", json=body, headers={"X-App-Secret": secret or app["secret"]})


def votex_webhook(payment_id, status="paid", amount=150.0, secret="whsec_t", ts=None):
    p = main.db.execute("select * from payments where id = ?", (payment_id,)).fetchone()
    event = {"id": "E1", "event": f"payment.{'succeeded' if status == 'paid' else 'failed'}", "livemode": False,
             "data": {"id": payment_id, "reference": f"{p['app_id']}-{p['reference']}" if p else "x", "status": status,
                      "amount": amount, "currency": "GHS", "paid_at": "2026-12-23T10:00:00+00:00" if status == "paid" else None}}
    body = json.dumps(event).encode()
    ts = ts or str(int(main.time.time()))
    return c.post("/api/payments/webhook", content=body, headers={
        "X-Votex-Webhook-Timestamp": ts, "X-Votex-Webhook-Signature": main.sign(secret.encode(), ts, body)})


def test_payment_create_is_namespaced_and_idempotent():
    assert pay(AC).status_code == 403  # not switched on yet
    switch(AC, payments=True)
    r = pay(AC, customer={"name": "Ama"}, metadata={"order": 1042})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["reference"] == "order-1042" and out["status"] == "pending" and out["checkout_url"].startswith("https://pay.")
    assert out["metadata"] == {"order": 1042} and out["livemode"] is False
    req, body = calls[-1]
    assert req.headers["Authorization"] == "Bearer vxp_test_k"
    assert body["reference"] == f"{AC['id']}-order-1042" and "notify_url" not in body
    again = pay(AC)  # a retry gets the same payment back
    assert again.status_code == 200 and again.json()["id"] == out["id"]
    assert pay(AC, amount=99.0).status_code == 409  # same reference, new amount
    assert pay(AC, amount=1.005, reference="r2").status_code == 422
    assert pay(AC, reference="r3", notify_url="ftp://shop/x").status_code == 422
    assert pay(AC, reference="r4", description="boom").status_code == 502
    assert pay(AC, secret="wrong").status_code == 404
    switch(AT, payments=True)  # another app can use the same reference: it's a different payment
    assert pay(AT).json()["id"] != out["id"]


def test_webhook_marks_paid_once_and_forwards_signed():
    switch(AC, payments=True)
    pid = pay(AC).json()["id"]
    assert votex_webhook(pid, secret="wrong").status_code == 401
    assert votex_webhook(pid, ts=str(int(main.time.time()) - 600)).status_code == 401
    assert votex_webhook(pid, amount=1.0).status_code == 200  # amount mismatch: ignored, not paid
    assert main.db.execute("select status from payments where id = ?", (pid,)).fetchone()[0] == "pending"
    calls.clear()
    assert votex_webhook(pid).status_code == 200
    req, body = calls[-1]
    assert str(req.url) == "http://shop/paid" and body["event"] == "payment.succeeded"
    assert body["data"]["reference"] == "order-1042" and body["data"]["status"] == "paid"
    assert req.headers["X-Kit-Signature"] == main.sign(AC["secret"].encode(), req.headers["X-Kit-Timestamp"], req.content)
    assert votex_webhook(pid, status="failed").status_code == 200  # paid is final
    got = c.get(f"/api/apps/{AC['id']}/payments/order-1042", headers={"X-App-Secret": AC["secret"]})
    assert got.json()["status"] == "paid" and got.json()["paid_at"]
    assert votex_webhook("nobody").status_code == 200  # not made through the kit


def test_webhook_asks_votex_to_retry_when_the_app_is_down():
    switch(AC, payments=True)
    pid = pay(AC, notify_url="http://down/paid").json()["id"]
    assert votex_webhook(pid).status_code == 502
    log = me.get(f"/api/logs?app={AC['id']}&kind=payments").json()["entries"]
    assert log[0]["status"] == 500 and "try again" in log[0]["note"]


def test_get_payment_asks_votex_when_still_pending():
    switch(AC, payments=True)
    pid = pay(AC, notify_url=None).json()["id"]
    url, h = f"/api/apps/{AC['id']}/payments/order-1042", {"X-App-Secret": AC["secret"]}
    assert c.get(url, headers=h).json()["status"] == "pending"
    votex_payments[pid] |= {"status": "paid", "paid_at": "2026-12-23T10:00:00+00:00"}  # webhook never came
    assert c.get(url, headers=h).json()["status"] == "paid"
    assert c.get(f"/api/apps/{AC['id']}/payments/nope", headers=h).status_code == 404
    acts = me.get(f"/api/apps/{AC['id']}/activity").json()["payments"]
    assert acts == [{"reference": "order-1042", "amount": 150.0, "status": "paid", "livemode": False, "at": acts[0]["at"]}]
