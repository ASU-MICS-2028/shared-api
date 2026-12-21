"""Compute against the fake Coolify: the same paths and answers, no server needed."""

import os
import tempfile
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

os.environ.update(
    COMPUTE_DB=str(Path(tempfile.mkdtemp()) / "compute.db"), KIT_KEY="kit", COOLIFY_TOKEN="fake-token",
    COOLIFY_SERVER_UUID="srv1", CAPACITY_MB="2048", ADMIN_EMAILS="admin@asumics.online",
    CLASS_GROUPS="nlp-group-3 nlp3: ama@school.example, kofi@school.example\\nse-company-a sea: yaw@school.example",
)

from fastapi.testclient import TestClient  # noqa: E402

from compute import app as compute  # noqa: E402
from compute import fake_coolify  # noqa: E402
from compute.coolify import Coolify  # noqa: E402

compute.coolify = Coolify("http://coolify", "fake-token", transport=httpx.ASGITransport(fake_coolify.app))
c = TestClient(compute.app)


def as_(email):
    return {"Authorization": "Bearer kit", "X-Member": email}


AMA, YAW, ADMIN = as_("ama@school.example"), as_("yaw@school.example"), as_("admin@asumics.online")


@pytest.fixture(autouse=True)
def reset():
    fake_coolify.reset()
    for t in ("stacks", "envs", "steps"):
        compute.db.execute(f"delete from {t}")  # noqa: S608


def make(name="ayamra", repo="ASU-MICS-2028/nlp-group-3-ayamra", who=AMA, **kw):
    r = c.post("/stacks", headers=who, json={"group": "nlp-group-3", "name": name, "repo": repo, **kw})
    assert r.status_code == 201, r.text
    return c.get(f"/stacks/{r.json()['id']}", headers=who).json()


def env(stack, name):
    return next(e for e in stack["envs"] if e["env"] == name)


def test_only_the_kit_can_call():
    assert c.get("/groups").status_code == 401
    assert c.get("/groups", headers={"Authorization": "Bearer nope", "X-Member": "a@b.c"}).status_code == 401


def test_members_see_only_their_groups():
    g = c.get("/groups", headers=AMA).json()
    assert [x["prefix"] for x in g["groups"]] == ["nlp-group-3"] and not g["admin"]
    assert [x["prefix"] for x in c.get("/groups", headers=ADMIN).json()["groups"]] == ["nlp-group-3", "se-company-a"]
    s = make()
    assert c.get(f"/stacks/{s['id']}", headers=YAW).status_code == 404


def test_setup_runs_six_steps_and_builds_dev():
    s = make(database=True, toolkit_app_id="a1b2c3d4", toolkit_app_secret="sec")
    assert [st["state"] for st in s["steps"]] == ["done"] * 6, s["steps"]
    assert [e["address"] for e in s["envs"]] == ["nlp3-ayamra-dev.asumics.online", "nlp3-ayamra-staging.asumics.online",
                                                  "nlp3-ayamra.asumics.online"]
    assert env(s, "dev")["status"] == "running" and env(s, "staging")["status"] == "not deployed"
    assert env(s, "dev")["days_left"] == 7
    (project,) = fake_coolify.state["projects"].values()
    assert project["name"] == "nlp-group-3" and project["environments"] == ["production", "dev", "staging"]
    apps = {a["environment_name"]: a for a in fake_coolify.state["apps"].values()}
    assert apps["production"]["git_branch"] == "main" and apps["dev"]["limits_memory"] == "512m"
    assert apps["dev"]["git_repository"] == "ASU-MICS-2028/nlp-group-3-ayamra"  # through Coolify's GitHub App
    assert apps["dev"]["github_app_uuid"] == "ghapp1"
    assert apps["dev"]["domains"] == "https://nlp3-ayamra-dev.asumics.online" and not apps["dev"]["autogenerate_domain"]
    envs = apps["dev"]["envs"]
    assert envs["TOOLKIT_APP_ID"] == "a1b2c3d4" and envs["DATABASE_URL"].startswith("postgres://")
    assert len(fake_coolify.state["databases"]) == 3


def test_setup_is_safe_to_run_again_and_reuses_the_group_project():
    s = make()
    assert c.post(f"/stacks/{s['id']}/setup", headers=AMA).status_code == 202
    make("second", repo="ASU-MICS-2028/nlp-group-3-second")
    assert len(fake_coolify.state["projects"]) == 1 and len(fake_coolify.state["apps"]) == 6


def test_a_failed_step_says_why_and_reruns_from_there(monkeypatch):
    real = compute.coolify.create_github_app

    async def refuse(**kw):
        raise compute.CoolifyError(422, "Coolify said 422: The server_uuid field is required.")
    monkeypatch.setattr(compute.coolify, "create_github_app", refuse)
    s = make()
    assert [st["state"] for st in s["steps"]] == ["done", "done", "done", "failed", "waiting", "waiting"]
    assert "server_uuid" in s["steps"][3]["message"]
    monkeypatch.setattr(compute.coolify, "create_github_app", real)
    c.post(f"/stacks/{s['id']}/setup", headers=AMA)
    s = c.get(f"/stacks/{s['id']}", headers=AMA).json()
    assert [st["state"] for st in s["steps"]] == ["done"] * 6


def test_making_a_repo_waits_for_the_github_app():
    r = c.post("/stacks", headers=AMA, json={"group": "nlp-group-3", "name": "fresh", "repo": ""})
    assert r.status_code == 422 and "GitHub App" in r.json()["detail"]


def test_names_kinds_and_two_stacks_a_group():
    bad = c.post("/stacks", headers=AMA, json={"group": "nlp-group-3", "name": "No Caps", "repo": "a/b"})
    assert bad.status_code == 422
    assert c.post("/stacks", headers=AMA, json={"group": "se-company-a", "name": "abc", "repo": "a/b"}).status_code == 404
    make("one", repo="a/one")
    assert c.post("/stacks", headers=AMA, json={"group": "nlp-group-3", "name": "one", "repo": "a/x"}).status_code == 409
    make("two", repo="a/two")
    r = c.post("/stacks", headers=AMA, json={"group": "nlp-group-3", "name": "three", "repo": "a/three"})
    assert r.status_code == 409 and "2 stacks" in r.json()["detail"]


def test_one_build_at_a_time(monkeypatch):
    monkeypatch.setattr(fake_coolify, "BUILD_SECONDS", 60)
    s = make()
    assert env(s, "dev")["status"] == "building"
    r = c.post(f"/stacks/{s['id']}/envs/staging/deploy", headers=AMA)
    assert r.status_code == 409 and "Another build" in r.json()["detail"]


def test_build_failures_and_memory_kills_get_named():
    broken = make("broken", repo="a/broken-app")
    assert env(broken, "dev")["status"] == "failed" and env(broken, "dev")["problem"] == "build"
    oom = make("oom", repo="a/oom-model", kind="model")
    assert env(oom, "dev")["status"] == "crashed" and env(oom, "dev")["problem"] == "memory"
    assert env(oom, "dev")["memory_mb"] == 1024


def test_memory_limits_and_the_full_server():
    s = make()
    r = c.patch(f"/stacks/{s['id']}/envs/dev", headers=AMA, json={"memory_mb": 1024})
    assert r.status_code == 200 and env(r.json(), "dev")["memory_mb"] == 1024
    r = c.patch(f"/stacks/{s['id']}/envs/dev", headers=AMA, json={"memory_mb": 1536})
    assert r.status_code == 403 and "system admin" in r.json()["detail"]
    # 1024 used of 2048; production needs 512 more, fine; then staging at 1024 would go over
    assert c.post(f"/stacks/{s['id']}/envs/production/deploy", headers=AMA).status_code == 202
    c.get(f"/stacks/{s['id']}", headers=AMA)  # the build finishes
    c.patch(f"/stacks/{s['id']}/envs/staging", headers=AMA, json={"memory_mb": 1024})
    r = c.post(f"/stacks/{s['id']}/envs/staging/deploy", headers=AMA)
    assert r.status_code == 507 and "1536 of 2048" in r.json()["detail"]
    r = c.post("/stacks", headers=AMA, json={"group": "nlp-group-3", "name": "big", "repo": "a/b", "kind": "model"})
    assert r.status_code == 507
    c.post(f"/stacks/{s['id']}/envs/dev/stop", headers=AMA)
    assert c.get("/groups", headers=AMA).json()["capacity"]["used_mb"] == 512


def test_leases_keep_running_stop_and_start():
    s = make()
    sid = s["id"]
    compute.db.execute("update envs set lease_until = '2020-01-01T00:00:00+00:00' where stack_id = ?", (sid,))
    assert env(c.post(f"/stacks/{sid}/envs/dev/keep", headers=AMA).json(), "dev")["days_left"] == 7
    stopped = c.post(f"/stacks/{sid}/envs/dev/stop", headers=AMA).json()
    assert env(stopped, "dev")["status"] == "stopped" and env(stopped, "dev")["lease_until"] is None
    started = c.post(f"/stacks/{sid}/envs/dev/start", headers=AMA).json()
    assert env(started, "dev")["status"] == "running"


def test_sweep_stops_expired_leases_with_grace_for_production_and_removes_old_stops():
    s = make()
    sid = s["id"]
    c.post(f"/stacks/{sid}/envs/production/deploy", headers=AMA)
    c.get(f"/stacks/{sid}", headers=AMA)
    past = (compute.now() - timedelta(days=1)).isoformat()
    compute.db.execute("update envs set lease_until = ? where stack_id = ?", (past, sid))
    assert c.post("/sweep").status_code == 401
    r = c.post("/sweep", headers={"Authorization": "Bearer kit"}).json()
    assert r["stopped"] == [f"{sid}/dev"]  # production is in its 3-week grace
    prod = env(c.get(f"/stacks/{sid}", headers=AMA).json(), "production")
    assert prod["status"] == "running" and prod["grace"]
    long_ago = (compute.now() - timedelta(days=31)).isoformat()
    compute.db.execute("update envs set stopped_at = ? where stack_id = ? and env = 'dev'", (long_ago, sid))
    r = c.post("/sweep", headers={"Authorization": "Bearer kit"}).json()
    assert r["removed"] == [f"{sid}/dev"] and len(fake_coolify.state["apps"]) == 2


def test_deleting_a_stack_removes_its_apps_and_databases():
    s = make(database=True)
    assert c.delete(f"/stacks/{s['id']}", headers=YAW).status_code == 404
    assert c.delete(f"/stacks/{s['id']}", headers=AMA).status_code == 204
    assert not fake_coolify.state["apps"] and not fake_coolify.state["databases"]
    assert c.get(f"/stacks/{s['id']}", headers=AMA).status_code == 404


# ---------- GitHub teams, linking and repos, against a stand-in GitHub ----------

import json as _json  # noqa: E402

import jwt as _jwt  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402

from compute.github import GitHub  # noqa: E402

_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = _key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                         serialization.NoEncryption()).decode()


class FakeGitHub:
    def __init__(self):
        self.teams = {"nlp-group-3": ["AmaCodes", "kofi-k", "yaw"], "cloud-builders": ["yaw"]}
        self.repos: dict[str, dict] = {}
        self.users = {"code-ama": "AmaCodes", "code-yaw": "yaw"}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path, auth = req.url.path, req.headers.get("authorization", "")
        if req.url.host == "github.com":
            code = dict(x.split("=") for x in req.content.decode().split("&"))["code"]
            return httpx.Response(200, json={"access_token": f"user-{code}"} if code in self.users
                                  else {"error_description": "The code passed is incorrect or expired."})
        if path == "/user":
            login = self.users[auth.split("user-")[1]]
            return httpx.Response(200, json={"login": login, "avatar_url": f"https://avatars.githubusercontent.com/u/{len(login)}?v=4"})
        if path == "/orgs/ASU-MICS-2028/installation":
            claims = _jwt.decode(auth.split()[1], _key.public_key(), algorithms=["RS256"])
            assert claims["iss"] == "123"
            return httpx.Response(200, json={"id": 9})
        if path == "/app/installations/9/access_tokens":
            return httpx.Response(201, json={"token": "inst"})
        assert auth == "Bearer inst", path
        if path == "/orgs/ASU-MICS-2028/teams":
            return httpx.Response(200, json=[{"slug": s, "name": s.title()} for s in self.teams])
        if path.endswith("/members"):
            return httpx.Response(200, json=[{"login": x, "avatar_url": f"https://avatars.githubusercontent.com/u/{len(x)}?v=4"}
                                             for x in self.teams[path.split("/")[4]]] + ([{"login": "sneaky", "avatar_url": "https://evil.example/x.png"}]
                                             if path.split("/")[4] == "cloud-builders" else []))
        if req.method == "POST" and path == "/orgs/ASU-MICS-2028/repos":
            body = _json.loads(req.content)
            self.repos[body["name"]] = {"private": body["private"], "branches": {"main"}, "teams": {}}
            return httpx.Response(201, json={})
        parts = path.split("/")
        if path.startswith("/repos/ASU-MICS-2028/"):
            repo = self.repos.get(parts[3])
            if repo is None:
                return httpx.Response(404, json={"message": "Not Found"})
            if path.endswith("/git/ref/heads/main"):
                return httpx.Response(200, json={"object": {"sha": "abc"}})
            if path.endswith("/git/refs"):
                b = _json.loads(req.content)["ref"].split("/")[-1]
                if b in repo["branches"]:
                    return httpx.Response(422, json={"message": "Reference already exists"})
                repo["branches"].add(b)
                return httpx.Response(201, json={})
            return httpx.Response(200, json={})
        if req.method == "PUT" and "/teams/" in path and "/repos/" in path:
            self.repos[parts[-1]]["teams"][parts[4]] = _json.loads(req.content)["permission"]
            return httpx.Response(204)
        return httpx.Response(404, json={"message": f"fake has no {req.method} {path}"})


@pytest.fixture
def gh(monkeypatch):
    fake = FakeGitHub()
    g = GitHub("123", "cid", "csecret", PEM.replace("\n", "\\n"), "ASU-MICS-2028", transport=httpx.MockTransport(fake))
    monkeypatch.setattr(compute, "github", g)
    monkeypatch.setattr(compute, "_synced_at", 0.0)
    for t in ("links", "teams"):
        compute.db.execute(f"delete from {t}")  # noqa: S608
    return fake


def link(who, code):
    url = c.get("/github/link", headers=who).json()["url"]
    state = url.split("state=")[1].split("&")[0]
    return c.post("/github/callback", headers=who, json={"code": code, "state": state})


def test_short_codes_are_short_and_unique():
    seen: set[str] = set()
    out = []
    for slug in ["nlp-group-3", "se-company-a", "cloud-builders", "nlp-group-3x", "ml"]:
        code = compute.short_code(slug, seen)
        seen.add(code)
        out.append(code)
    assert out == ["nlp3", "sea", "cb", "nlp3x", "ml"]
    assert compute.short_code("cloud-builders", {"cb"}) == "cb2"


def test_teams_become_groups_once_members_link_github(gh):
    g = c.get("/groups", headers=AMA).json()
    assert g["github"] == {"ready": True, "can_link": True, "login": None, "avatar": None}
    assert [x["prefix"] for x in g["groups"]] == ["nlp-group-3"]  # from CLASS_GROUPS only
    r = link(AMA, "code-ama")
    assert r.status_code == 200 and r.json() == {"login": "amacodes", "groups": ["nlp-group-3"]}
    g = c.get("/groups", headers=AMA).json()
    nlp = next(x for x in g["groups"] if x["prefix"] == "nlp-group-3")
    assert nlp["source"] == "github" and nlp["code"] == "nlp3" and nlp["unlinked"] == ["kofi-k", "yaw"]
    assert g["github"]["login"] == "amacodes"
    # yaw links and lands in both of his teams
    assert link(YAW, "code-yaw").json()["groups"] == ["cloud-builders", "nlp-group-3", "se-company-a"]


def test_linking_checks_the_state_and_one_login_per_member(gh):
    url = c.get("/github/link", headers=AMA).json()["url"]
    assert "redirect_uri=http" in url and "client_id=cid" in url
    state = url.split("state=")[1].split("&")[0]
    assert c.post("/github/callback", headers=YAW, json={"code": "code-ama", "state": state}).status_code == 400
    assert c.post("/github/callback", headers=AMA, json={"code": "bad", "state": state}).status_code == 502
    assert link(AMA, "code-ama").status_code == 200
    r = link(as_("other@school.example"), "code-ama")
    assert r.status_code == 409 and "another member" in r.json()["detail"]


def test_a_team_stack_gets_a_new_private_repo_built_through_coolifys_github_app(gh):
    link(AMA, "code-ama")
    r = c.post("/stacks", headers=AMA, json={"group": "nlp-group-3", "name": "ayamra", "repo": ""})
    assert r.status_code == 201, r.text
    s = c.get(f"/stacks/{r.json()['id']}", headers=AMA).json()
    assert [st["state"] for st in s["steps"]] == ["done"] * 6, s["steps"]
    assert s["repo"] == "ASU-MICS-2028/nlp-group-3-ayamra"
    repo = gh.repos["nlp-group-3-ayamra"]
    assert repo["private"] and repo["branches"] == {"main", "dev", "staging"} and repo["teams"] == {"nlp-group-3": "push"}
    apps = list(fake_coolify.state["apps"].values())
    assert {a["github_app_uuid"] for a in apps} == {"ghapp1"} and apps[0]["git_repository"] == "ASU-MICS-2028/nlp-group-3-ayamra"
    assert apps[0]["build_pack"] == "railpack"
    # running setup again changes nothing on GitHub
    compute.db.execute("delete from steps where stack_id = ? and n = 3", (s["id"],))
    c.post(f"/stacks/{s['id']}/setup", headers=AMA)
    assert "already there" in c.get(f"/stacks/{s['id']}", headers=AMA).json()["steps"][2]["message"]


def test_github_outage_keeps_the_last_teams(gh, monkeypatch):
    link(AMA, "code-ama")
    async def down():
        raise compute.GitHubError(0, "Couldn't reach GitHub")
    monkeypatch.setattr(compute.github, "teams", down)
    monkeypatch.setattr(compute, "_synced_at", 0.0)
    g = c.get("/groups", headers=AMA).json()
    assert next(x for x in g["groups"] if x["prefix"] == "nlp-group-3")["source"] == "github"


def test_github_pictures_come_from_github_only(gh):
    link(AMA, "code-ama")
    g = c.get("/groups", headers=AMA).json()
    assert g["github"]["avatar"] == "https://avatars.githubusercontent.com/u/8?v=4&s=96"
    nlp = next(x for x in g["groups"] if x["prefix"] == "nlp-group-3")
    ama = next(p for p in nlp["people"] if p["linked"])
    assert ama == {"email": "ama@school.example", "login": "amacodes", "avatar": "https://avatars.githubusercontent.com/u/8?v=4&s=96",
                   "linked": True}
    assert [p["login"] for p in nlp["people"] if not p["linked"]] == ["kofi-k", "yaw"]
    assert all(p["avatar"].startswith("https://avatars.githubusercontent.com/") for p in nlp["people"] if p["login"])
    assert next(p for p in nlp["people"] if p["email"] == "kofi@school.example")["avatar"] is None  # added by hand, no GitHub
    assert c.get("/github/me", headers=AMA).json()["login"] == "amacodes"
    assert c.get("/github/me", headers=YAW).json() == {"login": None, "avatar": None}
    assert compute.avatar("sneaky") is None  # a picture from anywhere else is never kept
