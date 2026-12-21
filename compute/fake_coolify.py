"""A stand-in Coolify for tests and local work, with the same paths and answers as the real one.

Run it on its own:  FAKE_BUILD_SECONDS=6 uvicorn compute.fake_coolify:app --port 8100
Repos with "broken" in the name fail to build; "oom" builds but is killed for memory;
"slow" builds then answers 503 until it warms up.
"""

import os
import secrets
import time

from fastapi import FastAPI, HTTPException, Request

BUILD_SECONDS = float(os.environ.get("FAKE_BUILD_SECONDS", "0"))
TOKEN = os.environ.get("FAKE_COOLIFY_TOKEN", "fake-token")

app = FastAPI(title="Fake Coolify")
state: dict = {"projects": {}, "apps": {}, "deployments": {}, "databases": {}}


def uid() -> str:
    return secrets.token_hex(12)


@app.middleware("http")
async def bearer(request: Request, call_next):
    from fastapi.responses import JSONResponse
    if request.headers.get("authorization") != f"Bearer {TOKEN}":
        return JSONResponse({"message": "Unauthenticated."}, 401)
    return await call_next(request)


def reset() -> None:
    for v in state.values():
        v.clear()


@app.get("/api/v1/projects")
async def projects():
    return [{"uuid": u, "name": p["name"], "description": p["description"]} for u, p in state["projects"].items()]


@app.post("/api/v1/projects", status_code=201)
async def create_project(body: dict):
    if not body.get("name"):
        raise HTTPException(422, "The name field is required.")
    u = uid()
    state["projects"][u] = {"name": body["name"], "description": body.get("description", ""),
                            "environments": ["production"]}  # Coolify makes this one by itself
    return {"uuid": u}


def project(u: str) -> dict:
    if u not in state["projects"]:
        raise HTTPException(404, "Project not found.")
    return state["projects"][u]


@app.get("/api/v1/projects/{u}/environments")
async def environments(u: str):
    return [{"name": n} for n in project(u)["environments"]]


@app.post("/api/v1/projects/{u}/environments", status_code=201)
async def create_environment(u: str, body: dict):
    p = project(u)
    if body["name"] in p["environments"]:
        raise HTTPException(409, "Environment with this name already exists.")
    p["environments"].append(body["name"])
    return {"uuid": uid()}


@app.get("/api/v1/github-apps")
async def github_apps():
    return [{"uuid": "ghapp1", "name": "asu-mics-2028-server", "organization": "ASU-MICS-2028"}]


@app.post("/api/v1/applications/private-github-app", status_code=201)
async def create_github_app(body: dict):
    if body.get("github_app_uuid") != "ghapp1":
        raise HTTPException(404, "Github App not found.")
    return await create_app(body)


@app.post("/api/v1/applications/public", status_code=201)
async def create_app(body: dict):
    for f in ("project_uuid", "server_uuid", "git_repository", "git_branch", "build_pack"):
        if not body.get(f):
            raise HTTPException(422, f"The {f} field is required.")
    p = project(body["project_uuid"])
    if body.get("environment_name") not in p["environments"]:
        raise HTTPException(404, "Environment not found.")
    taken = {d for a in state["apps"].values() for d in a["fqdn"].split(",") if d}
    if body.get("domains") and set(body["domains"].split(",")) & taken:
        raise HTTPException(409, "Domain conflicts detected.")
    u = uid()
    state["apps"][u] = {**body, "uuid": u, "fqdn": body.get("domains", ""), "status": "exited", "envs": {}}
    return {"uuid": u}


def get(u: str) -> dict:
    if u not in state["apps"]:
        raise HTTPException(404, "Application not found.")
    return state["apps"][u]


def settle(a: dict) -> None:
    """Moves a build along by the clock, so polling sees it finish."""
    d = state["deployments"].get(a.get("deployment"))
    if d and d["status"] == "in_progress" and time.monotonic() - d["started"] >= BUILD_SECONDS:
        repo = a["git_repository"]
        d["status"] = "failed" if "broken" in repo else "finished"
        a["status"] = ("exited:unhealthy" if "broken" in repo or "oom" in repo else "running:healthy")


@app.get("/api/v1/applications/{u}")
async def show_app(u: str):
    a = get(u)
    settle(a)
    return {k: v for k, v in a.items() if k != "envs"}


@app.patch("/api/v1/applications/{u}")
async def update_app(u: str, body: dict):
    get(u).update(body)
    return {"uuid": u}


@app.patch("/api/v1/applications/{u}/envs/bulk", status_code=201)
async def bulk_envs(u: str, body: dict):
    a = get(u)
    for e in body["data"]:
        a["envs"][e["key"]] = e["value"]
    return [{"key": k} for k in a["envs"]]


@app.post("/api/v1/deploy")
async def deploy(uuid: str, force: str = "false"):
    a = get(uuid)
    d = uid()
    state["deployments"][d] = {"status": "in_progress", "started": time.monotonic(), "app": uuid}
    a["deployment"], a["status"] = d, "starting"
    settle(a)
    return {"deployments": [{"message": "Deployment request queued.", "resource_uuid": uuid, "deployment_uuid": d}]}


@app.get("/api/v1/deployments/{d}")
async def deployment(d: str):
    if d not in state["deployments"]:
        raise HTTPException(404, "Deployment not found.")
    dep = state["deployments"][d]
    settle(get(dep["app"]))
    return {"deployment_uuid": d, "status": dep["status"],
            "logs": "[]" if dep["status"] != "failed" else '[{"output":"npm ERR! missing script: build"}]'}


@app.get("/api/v1/applications/{u}/logs")
async def logs(u: str, lines: int = 100):
    a = get(u)
    if "oom" in a["git_repository"] and a["status"].startswith("exited"):
        return {"logs": "Loading model...\nKilled\ncontainer exited with code 137 (OOMKilled)"}
    if "broken" in a["git_repository"]:
        return {"logs": "npm ERR! missing script: build"}
    return {"logs": "Listening on port 3000"}


@app.post("/api/v1/applications/{u}/stop")
async def stop(u: str):
    get(u)["status"] = "exited"
    return {"message": "Application stopping request queued."}


@app.post("/api/v1/applications/{u}/start")
async def start(u: str):
    a = get(u)
    a["status"] = "running:healthy" if a.get("deployment") else "exited"
    return {"message": "Deployment request queued.", "deployment_uuid": uid()}


@app.delete("/api/v1/applications/{u}")
async def delete_app(u: str):
    get(u)
    del state["apps"][u]
    return {"message": "Application deleted."}


@app.post("/api/v1/databases/postgresql")
async def create_postgres(body: dict):
    project(body["project_uuid"])
    u = uid()
    state["databases"][u] = body
    return {"uuid": u, "internal_db_url": f"postgres://postgres:{secrets.token_hex(8)}@{u}:5432/postgres"}


@app.delete("/api/v1/databases/{u}")
async def delete_database(u: str):
    if state["databases"].pop(u, None) is None:
        raise HTTPException(404, "Database not found.")
    return {"message": "Database deletion request queued."}
