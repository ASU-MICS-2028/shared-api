import asyncio
import json
import os
import tempfile
from pathlib import Path

import httpx
import pytest

os.environ.update(
    DB_PATH=str(Path(tempfile.mkdtemp()) / "test.db"), ALLOW_PRIVATE_URLS="1",
    SERVICE_CODE="*920*260#", NALO_PATH_TOKEN="tok", ADMIN_TOKEN="adm",
    NALO_SMS_API_KEY="key", NALO_SMS_SENDER_ID="Class", SMS_DAILY_LIMIT="2",
    R2_ENDPOINT="https://r2.example", R2_BUCKET="b", R2_ACCESS_KEY_ID="k", R2_SECRET_ACCESS_KEY="s",
    STORAGE_QUOTA_MB="1", VMS_API_KEY="vk", EMAIL_DOMAINS="asumics.online", EMAIL_DAILY_LIMIT="3",
)

from fastapi.testclient import TestClient  # noqa: E402

from gateway import main  # noqa: E402

calls = []


def fake_app(request: httpx.Request) -> httpx.Response:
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

    def generate_presigned_url(self, op, Params, ExpiresIn):
        return f"https://signed.example/{Params['Key']}?exp={ExpiresIn}"


main.s3 = FakeS3()
c = TestClient(main.app)
ADMIN = {"Authorization": "Bearer adm"}


def register(name, host, fmt="gateway", option=None, sms=False):
    r = c.post("/api/apps", json={"name": name, "team": "Team", "contact": "t@x", "url": f"http://{host}/ussd", "format": fmt})
    assert r.status_code == 201, r.text
    a = r.json()
    if option is not None:
        assert c.post(f"/api/admin/apps/{a['id']}/live", json={"option": option}, headers=ADMIN).status_code == 200
    if sms:
        assert c.post(f"/api/admin/apps/{a['id']}/sms/on", headers=ADMIN).json()["sms"] is True
    return a


@pytest.fixture(autouse=True)
def reset():
    main.db.execute("delete from apps")
    main.db.execute("delete from sms")
    main.db.execute("delete from files")
    main.db.execute("delete from emails")
    main.s3.objects.clear()
    main.sessions.clear()
    calls.clear()
    global AC, AT, NL, DOWN, SANDBOX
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


def test_owner_can_edit_with_secret_only():
    url = f"/api/apps/{SANDBOX['id']}"
    assert c.get(url, headers={"X-App-Secret": "wrong"}).status_code == 404
    r = c.patch(url, json={"url": "http://nalo/ussd", "format": "nalo"}, headers={"X-App-Secret": SANDBOX["secret"]})
    assert r.status_code == 200 and r.json()["format"] == "nalo"
    assert "secret" not in r.json()
    assert c.patch(url, json={"format": "soap"}, headers={"X-App-Secret": SANDBOX["secret"]}).status_code == 422


def test_admin_required_and_options_unique():
    assert c.get("/api/admin/apps").status_code == 401
    r = c.post(f"/api/admin/apps/{SANDBOX['id']}/live", json={"option": "0"}, headers=ADMIN)
    assert r.status_code == 409
    c.post(f"/api/admin/apps/{AC['id']}/disabled", headers=ADMIN)
    assert "AutoCare" not in nalo("*920*260#", new=True)["MSG"]


def test_private_urls_refused(monkeypatch):
    monkeypatch.setattr(main, "ALLOW_PRIVATE_URLS", False)
    for url in ("http://example.com/ussd", "https://127.0.0.1/ussd", "https://10.0.0.5/ussd", "https://[::1]/x"):
        with pytest.raises(ValueError):
            asyncio.run(main.check_url(url))
    r = c.post("/api/apps", json={"name": "Evil", "team": "Team", "contact": "t@x", "url": "https://169.254.169.254/"})
    assert r.status_code == 422


def test_pages_and_agent_prompt():
    for path in ("/", "/admin", "/static/portal.js", "/static/style.css"):
        assert c.get(path).status_code == 200, path
    r = c.get("/agent.md")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert "X-USSD-Signature" in r.text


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


def test_sms_needs_secret_ghana_number_and_approved_app():
    assert sms(AC, secret="wrong").status_code == 404
    assert sms(AC, to="+44 7700 900123").status_code == 422
    assert sms(NL).status_code == 403  # live on the menu, but SMS not switched on
    c.post(f"/api/admin/apps/{AC['id']}/disabled", headers=ADMIN)
    assert sms(AC).status_code == 403
    assert not any(r.url.host == "sms.nalosolutions.com" for r, _ in calls)


def test_sms_switch_is_separate_from_the_menu():
    assert sms(SANDBOX).status_code == 403
    assert c.post(f"/api/admin/apps/{SANDBOX['id']}/sms/on").status_code == 401  # admin only
    c.post(f"/api/admin/apps/{SANDBOX['id']}/sms/on", headers=ADMIN)
    assert sms(SANDBOX).status_code == 200  # SMS-only app, no menu slot needed
    assert "Sandboxed" not in nalo("*920*260#", new=True)["MSG"]
    c.post(f"/api/admin/apps/{SANDBOX['id']}/sms/off", headers=ADMIN)
    assert sms(SANDBOX).status_code == 403


def files(app, method="get", name="", secret=None, **kw):
    path = f"/api/apps/{app['id']}/files" + (f"/{name}" if name else "")
    return c.request(method, path, headers={"X-App-Secret": secret or app["secret"], **kw.pop("headers", {})}, **kw)


def test_storage_upload_list_link_delete():
    assert files(AC).status_code == 403  # not switched on yet
    c.post(f"/api/admin/apps/{AC['id']}/storage/on", headers=ADMIN)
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
    c.post(f"/api/admin/apps/{AC['id']}/storage/on", headers=ADMIN)
    assert files(AC, "put", "a.txt", content=b"x", secret="wrong").status_code == 404
    assert files(AT, "put", "a.txt", content=b"x").status_code == 403  # another app, switch off
    for bad in ("../x", "a/../../b", ".hidden", "a b.txt"):
        assert files(AC, "put", bad, content=b"x").status_code in (404, 422), bad
    assert files(AC, "put", "big.bin", content=b"x" * 600_000).status_code == 201
    assert files(AC, "put", "big2.bin", content=b"x" * 600_000).status_code == 507  # 1 MB quota
    assert files(AC, "put", "big.bin", content=b"x" * 900_000).status_code == 201  # replacing doesn't double count
    c.post(f"/api/admin/apps/{AC['id']}/storage/off", headers=ADMIN)
    assert files(AC).status_code == 403


def email(app, secret=None, headers=None, **kw):
    body = {"to": "ama@example.com", "subject": "Your receipt", "html": "<p>Thanks, Ama.</p>"} | kw
    return c.post(f"/api/apps/{app['id']}/email", json=body,
                  headers={"X-App-Secret": secret or app["secret"], **(headers or {})})


def test_email_sends_through_vms_with_daily_limit():
    assert email(AC).status_code == 403  # not switched on yet
    c.post(f"/api/admin/apps/{AC['id']}/email/on", headers=ADMIN)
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
    c.post(f"/api/admin/apps/{AC['id']}/email/on", headers=ADMIN)
    assert email(AC, secret="wrong").status_code == 404
    assert email(AT).status_code == 403  # another app, switch off
    for bad in ({"from_email": "ceo@gmail.com"}, {"from_email": "x@asumics.online.evil.com"},
                {"from_name": "Bank <x@y.com>"}, {"from_name": "A\r\nBcc: z@y.com"},
                {"to": "not-an-email"}, {"to": []}, {"to": [f"p{i}@x.com" for i in range(11)]}):
        assert email(AC, **bad).status_code == 422, bad
    r = email(AC, to="bad@x.com")
    assert r.status_code == 422 and "bounced" in r.json()["detail"]
    assert not any(b.get("to") in (["not-an-email"], []) for _, b in calls)
    c.post(f"/api/admin/apps/{AC['id']}/disabled", headers=ADMIN)
    assert email(AC).status_code == 403
