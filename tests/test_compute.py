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
    assert apps["dev"]["git_repository"] == "https://github.com/ASU-MICS-2028/nlp-group-3-ayamra"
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
    real = compute.coolify.create_public_app

    async def refuse(**kw):
        raise compute.CoolifyError(422, "Coolify said 422: The server_uuid field is required.")
    monkeypatch.setattr(compute.coolify, "create_public_app", refuse)
    s = make()
    assert [st["state"] for st in s["steps"]] == ["done", "done", "done", "failed", "waiting", "waiting"]
    assert "server_uuid" in s["steps"][3]["message"]
    monkeypatch.setattr(compute.coolify, "create_public_app", real)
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
