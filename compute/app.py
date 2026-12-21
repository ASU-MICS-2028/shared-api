"""Compute: class stacks on the class Coolify server.

A small service of its own so the Coolify token never sits in the public kit. Only the kit
calls it, with KIT_KEY, and says which signed-in member is asking (X-Member).

A stack is one project of one group: a repo with dev, staging and main branches, deployed as
three Coolify apps at <code>-<name>-dev, <code>-<name>-staging and <code>-<name> on our domain.
Setup runs in six steps that are safe to run again: a failed step is fixed, then rerun.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import time
import os
import re
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from compute.coolify import Coolify, CoolifyError
from compute.github import GitHub, GitHubError

log = logging.getLogger("compute")

DB_PATH = os.environ.get("COMPUTE_DB", "/data/compute.db")
KIT_KEY = os.environ.get("KIT_KEY", "")
DOMAIN = os.environ.get("DOMAIN", "asumics.online")
REPO_OWNER = os.environ.get("REPO_OWNER", "ASU-MICS-2028")
TOOLKIT_URL = os.environ.get("TOOLKIT_URL", f"https://kit.{DOMAIN}")
SERVER_UUID = os.environ.get("COOLIFY_SERVER_UUID", "")
GITHUB_APP_UUID = os.environ.get("COOLIFY_GITHUB_APP_UUID", "")  # empty until the class GitHub App exists
CAPACITY_MB = int(os.environ.get("CAPACITY_MB", "6144"))  # of the server's 8 GB; the rest is Coolify and the kit
SERVER_MB = int(os.environ.get("SERVER_MB", "8192"))
STACKS_PER_GROUP = 2
DB_MB = 256
ADMIN_EMAILS = {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}

coolify = Coolify(os.environ.get("COOLIFY_URL", "http://localhost:8100"), os.environ.get("COOLIFY_TOKEN", ""))

# kind: default memory, most a member may set without an admin, Coolify build pack, port
KINDS = {
    "web": {"memory": 512, "max": 1024, "build": "railpack", "port": "3000"},  # Coolify's default now; nixpacks is deprecated
    "compose": {"memory": 512, "max": 1024, "build": "dockercompose", "port": "3000"},
    "model": {"memory": 1024, "max": 2048, "build": "dockerfile", "port": "8000"},
}
ADMIN_MAX_MB = 4096
# env name, git branch, address suffix, lease in days
ENVS = [("dev", "dev", "-dev", 7), ("staging", "staging", "-staging", 7), ("production", "main", "", 30)]
LEASE = {e[0]: e[3] for e in ENVS}
GRACE_DAYS = 21  # production only: it keeps running this long past its lease, with a warning
DELETE_AFTER_DAYS = 30  # stopped this long and the app goes
STEPS = ["Project", "Environments", "Repository", "Applications", "Settings", "First deploy"]
NAME = re.compile(r"[a-z][a-z0-9-]{1,22}[a-z0-9]")
OWNER, REPO_NAME = re.compile(r"[A-Za-z0-9-]{1,39}"), re.compile(r"[A-Za-z0-9._-]{1,100}")


def parse_repo(repo: str) -> tuple[str, str] | None:
    """owner/name or a github.com link, with or without .git. No backtracking regex on what people type."""
    r = repo.strip().removeprefix("https://github.com/").removesuffix("/").removesuffix(".git")
    owner, _, name = r.partition("/")
    return (owner, name) if OWNER.fullmatch(owner) and REPO_NAME.fullmatch(name) else None


def parse_groups(text: str) -> dict[str, dict]:
    """CLASS_GROUPS lines: `nlp-group-3 nlp3: a@x.com, b@y.com`. Until the class GitHub App can read teams."""
    groups = {}
    for line in text.replace("\\n", "\n").splitlines():
        if ":" not in line:
            continue
        head, people = line.split(":", 1)
        parts = head.split()
        if len(parts) != 2:
            continue
        groups[parts[0]] = {"prefix": parts[0], "code": parts[1],
                            "members": {p.strip().lower() for p in people.split(",") if p.strip()}}
    return groups


CONFIG_GROUPS = parse_groups(os.environ.get("CLASS_GROUPS", ""))
github = GitHub(os.environ.get("GITHUB_APP_ID", ""), os.environ.get("GITHUB_CLIENT_ID", ""),
                os.environ.get("GITHUB_CLIENT_SECRET", ""), os.environ.get("GITHUB_PRIVATE_KEY", ""), REPO_OWNER)
LINK_CALLBACK = f"{TOOLKIT_URL}/api/github/callback"
TEAMS_FRESH_SECONDS = 600

db = sqlite3.connect(DB_PATH, isolation_level=None, check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
create table if not exists stacks(id text primary key, grp text not null, name text not null, kind text not null,
    repo text not null, database integer not null, toolkit_app_id text, toolkit_app_secret text,
    created_by text not null, created_at text not null, project_uuid text, unique (grp, name));
create table if not exists envs(stack_id text not null, env text not null, branch text not null, address text not null,
    memory_mb integer not null, app_uuid text, db_uuid text, db_url text, secret_key text not null,
    deployment_uuid text, status text not null, problem text, lease_until text, stopped_at text, deployed_at text,
    primary key (stack_id, env));
create table if not exists links(email text primary key, login text not null unique, linked_at text not null);
create table if not exists avatars(login text primary key, url text not null);
create table if not exists teams(slug text primary key, name text not null, code text not null, logins text not null,
    synced_at text not null);
create table if not exists steps(stack_id text not null, n integer not null, state text not null, message text,
    at text, primary key (stack_id, n));
""")
locks: dict[str, asyncio.Lock] = {}
_synced_at = 0.0


def short_code(slug: str, taken: set[str]) -> str:
    """nlp-group-3 -> nlp3, se-company-a -> sea, cloud-builders -> cb. Unique among groups."""
    parts = [p for p in re.split(r"[^a-z0-9]+", slug.lower()) if p]
    if not parts:
        parts = ["g"]
    if len(parts) > 1 and len(parts[-1]) <= 2:
        code = parts[0][:6] + parts[-1]
    elif len(parts) > 1:
        code = "".join(p[0] for p in parts)
    else:
        code = parts[0][:8]
    base, n = code, 2
    while code in taken:
        code, n = f"{base}{n}", n + 1
    return code


async def sync_teams(force: bool = False) -> None:
    """Copies the org's GitHub teams into groups, at most every 10 minutes. Keeps the last copy if GitHub fails."""
    global _synced_at
    if not github.ready or (not force and time.monotonic() - _synced_at < TEAMS_FRESH_SECONDS):
        return
    _synced_at = time.monotonic()
    try:
        teams = await github.teams()
    except GitHubError as e:
        log.warning("team sync: %s", e)
        return
    known = {r["slug"]: r["code"] for r in db.execute("select slug, code from teams")}
    taken = {g["code"] for g in CONFIG_GROUPS.values()} | set(known.values())
    for t in teams:
        for login, url in t.get("avatars", {}).items():
            save_avatar(login, url)
        code = known.get(t["slug"]) or CONFIG_GROUPS.get(t["slug"], {}).get("code") or short_code(t["slug"], taken)
        taken.add(code)
        db.execute("insert into teams values (?,?,?,?,?) on conflict(slug) do update set name = excluded.name,"
                   " logins = excluded.logins, synced_at = excluded.synced_at",
                   (t["slug"], t["name"], code, json.dumps(t["logins"]), iso(now())))
    gone = {r["slug"] for r in db.execute("select slug from teams")} - {t["slug"] for t in teams}
    for slug in gone:  # a deleted team stops being a group; its stacks stay, visible to admins
        db.execute("delete from teams where slug = ?", (slug,))


def save_avatar(login: str, url: str) -> None:
    """GitHub's public profile picture. Only github.com addresses, so the portal loads nothing else."""
    if url.startswith("https://avatars.githubusercontent.com/"):
        db.execute("insert into avatars values (?,?) on conflict(login) do update set url = excluded.url", (login, url))


def avatar(login: str | None) -> str | None:
    row = db.execute("select url from avatars where login = ?", (login,)).fetchone() if login else None
    if not row:
        return None
    return row["url"] + ("&" if "?" in row["url"] else "?") + "s=96"  # small, retina-sharp at 48 px


def people(g: dict) -> list[dict]:
    """Everyone in a group for the portal: linked members with their email, then teammates yet to link."""
    by_email = {r["email"]: r["login"] for r in db.execute("select email, login from links")}
    out = [{"email": e, "login": by_email.get(e), "avatar": avatar(by_email.get(e)), "linked": True}
           for e in sorted(g["members"])]
    out += [{"email": None, "login": x, "avatar": avatar(x), "linked": False} for x in g["unlinked"]]
    return out


def all_groups() -> dict[str, dict]:
    """Groups from GitHub teams (members who linked GitHub), plus any from CLASS_GROUPS."""
    linked = {r["login"]: r["email"] for r in db.execute("select login, email from links")}
    groups = {k: {**g, "source": "config", "logins": [], "unlinked": []} for k, g in CONFIG_GROUPS.items()}
    for t in db.execute("select * from teams"):
        logins = json.loads(t["logins"])
        g = groups.setdefault(t["slug"], {"prefix": t["slug"], "code": t["code"], "members": set(), "unlinked": []})
        g.update(source="github", logins=logins, name=t["name"])
        g["members"] = set(g["members"]) | {linked[x] for x in logins if x in linked}
        g["unlinked"] = [x for x in logins if x not in linked]
    return groups


def now() -> datetime:
    return datetime.now(UTC)


def iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


@asynccontextmanager
async def lifespan(_):
    yield
    await coolify.http.aclose()


app = FastAPI(title="Compute", docs_url=None, redoc_url=None, lifespan=lifespan)


# ---------- who is asking ----------

class Caller:
    def __init__(self, email: str):
        self.email = email
        self.admin = email in ADMIN_EMAILS
        self.groups = {k for k, g in all_groups().items() if email in g["members"]}

    def can_see(self, grp: str) -> bool:
        return self.admin or grp in self.groups


def caller(authorization: str = Header(""), x_member: str = Header("")) -> Caller:
    if not KIT_KEY or not hmac.compare_digest(authorization.encode(), f"Bearer {KIT_KEY}".encode()):
        raise HTTPException(401, "Only the kit calls this service")
    if "@" not in x_member:
        raise HTTPException(401, "Say which member is asking")
    return Caller(x_member.strip().lower())


# ---------- reading ----------

def stack_row(stack_id: str, who: Caller) -> sqlite3.Row:
    s = db.execute("select * from stacks where id = ?", (stack_id,)).fetchone()
    if s is None or not who.can_see(s["grp"]):
        raise HTTPException(404, "No stack with that ID in your groups")
    return s


def env_rows(stack_id: str) -> list[sqlite3.Row]:
    order = {e[0]: i for i, e in enumerate(ENVS)}
    return sorted(db.execute("select * from envs where stack_id = ?", (stack_id,)).fetchall(),
                  key=lambda r: order[r["env"]])


def env_row(stack_id: str, env: str) -> sqlite3.Row:
    r = db.execute("select * from envs where stack_id = ? and env = ?", (stack_id, env)).fetchone()
    if r is None:
        raise HTTPException(404, "Use dev, staging or production")
    return r


def footprint(e: sqlite3.Row, has_db: bool) -> int:
    return e["memory_mb"] + (DB_MB if has_db and e["db_uuid"] else 0)


def used_mb(skip: tuple[str, str] | None = None) -> int:
    """Memory handed out to everything that's running or about to run."""
    rows = db.execute("select e.*, s.database from envs e join stacks s on s.id = e.stack_id"
                      " where e.status in ('building', 'running', 'crashed')").fetchall()
    return sum(footprint(r, bool(r["database"])) for r in rows if (r["stack_id"], r["env"]) != skip)


def capacity() -> dict:
    return {"used_mb": used_mb(), "limit_mb": CAPACITY_MB, "server_mb": SERVER_MB,
            "building": db.execute("select count(*) from envs where status = 'building'").fetchone()[0]}


def lease_out(e: sqlite3.Row) -> dict:
    if e["status"] not in ("running", "crashed", "building") or not e["lease_until"]:
        return {"lease_until": None, "days_left": None, "grace": False}
    until = datetime.fromisoformat(e["lease_until"])
    left = (until - now()).total_seconds() / 86400
    return {"lease_until": e["lease_until"], "days_left": max(0, round(left, 1)),
            "grace": e["env"] == "production" and left < 0}


def stack_out(s: sqlite3.Row) -> dict:
    g = all_groups().get(s["grp"], {"code": s["grp"]})
    steps = {r["n"]: r for r in db.execute("select * from steps where stack_id = ?", (s["id"],))}
    return {
        "id": s["id"], "group": s["grp"], "name": s["name"], "kind": s["kind"], "repo": s["repo"],
        "database": bool(s["database"]), "toolkit_app_id": s["toolkit_app_id"], "created_by": s["created_by"],
        "created_at": s["created_at"], "code": g["code"],
        "limits": {"memory_max_mb": KINDS[s["kind"]]["max"], "admin_max_mb": ADMIN_MAX_MB},
        "steps": [{"n": n, "name": name, "state": steps[n]["state"] if n in steps else "waiting",
                   "message": steps[n]["message"] if n in steps else None,
                   "at": steps[n]["at"] if n in steps else None} for n, name in enumerate(STEPS, 1)],
        "envs": [{"env": e["env"], "branch": e["branch"], "address": e["address"], "url": f"https://{e['address']}",
                  "memory_mb": e["memory_mb"], "status": e["status"], "problem": e["problem"],
                  "deployed_at": e["deployed_at"], "stopped_at": e["stopped_at"], "database": bool(e["db_uuid"]),
                  **lease_out(e)} for e in env_rows(s["id"])],
    }


# ---------- setup steps ----------
# Each one checks what is already there before making anything, so running it again is safe.

def set_step(stack_id: str, n: int, state: str, message: str | None = None) -> None:
    db.execute("insert into steps values (?,?,?,?,?) on conflict(stack_id, n) do update set state = excluded.state,"
               " message = excluded.message, at = excluded.at", (stack_id, n, state, message, iso(now())))


def repo_url(repo: str) -> str:
    owner, name = parse_repo(repo)
    return f"https://github.com/{owner}/{name}"


async def step_project(s, envs):
    g = all_groups().get(s["grp"], {"prefix": s["grp"]})
    if s["project_uuid"] and any(p["uuid"] == s["project_uuid"] for p in await coolify.projects()):
        return "Already there"
    found = next((p for p in await coolify.projects() if p["name"] == g["prefix"]), None)
    uuid = found["uuid"] if found else await coolify.create_project(g["prefix"], f"Class stacks for {g['prefix']}")
    db.execute("update stacks set project_uuid = ? where grp = ?", (uuid, s["grp"]))
    return "Found the group's project" if found else f"Made project {g['prefix']}"


async def step_environments(s, envs):
    have = {e["name"] for e in await coolify.environments(s["project_uuid"])}
    made = [e[0] for e in ENVS if e[0] not in have]
    for name in made:
        await coolify.create_environment(s["project_uuid"], name)
    return f"Made {', '.join(made)}" if made else "Already there"


async def step_repository(s, envs):
    own = f"{REPO_OWNER}/{s['grp']}-{s['name']}"
    g = all_groups().get(s["grp"])
    team = github.ready and g is not None and g.get("source") == "github"
    if not s["repo"] or (s["repo"] == own and team):  # ours to make, or to check again
        if not team:
            raise StepFailed("Making a repo needs the class GitHub App and a GitHub team. Connect an existing repo instead")
        name = f"{s['grp']}-{s['name']}"
        done = await github.make_repo(name, s["grp"], f"{s['name']} by {s['grp']}, deployed from the class kit")
        db.execute("update stacks set repo = ? where id = ?", (f"{REPO_OWNER}/{name}", s["id"]))
        return f"{REPO_OWNER}/{name}: " + (", ".join(done) if done else "already there") + f", {s['grp']} can push"
    if not parse_repo(s["repo"]):
        raise StepFailed("Use owner/name or a github.com link")
    return f"Using {repo_url(s['repo'])} with branches dev, staging and main"


async def coolify_github_app() -> str | None:
    """Coolify's own GitHub App for the class org, so it can build private repos there."""
    if GITHUB_APP_UUID:
        return GITHUB_APP_UUID
    try:
        apps = await coolify.github_apps()
    except CoolifyError:
        return None
    match = next((a for a in apps if (a.get("organization") or "").lower() == REPO_OWNER.lower()), None)
    return match["uuid"] if match else None


async def step_applications(s, envs):
    k, made = KINDS[s["kind"]], []
    for e in envs:
        if e["app_uuid"] and await coolify.app(e["app_uuid"]):
            await coolify.update_app(e["app_uuid"], limits_memory=f"{e['memory_mb']}m")
            continue
        fields = {
            "project_uuid": s["project_uuid"], "server_uuid": SERVER_UUID, "environment_name": e["env"],
            "git_repository": repo_url(s["repo"]), "git_branch": e["branch"], "build_pack": k["build"],
            "ports_exposes": k["port"], "name": e["address"].split(".")[0], "domains": f"https://{e['address']}",
            "limits_memory": f"{e['memory_mb']}m", "instant_deploy": False, "autogenerate_domain": False,
            "is_auto_deploy_enabled": False, "is_force_https_enabled": True,
        }
        if s["kind"] == "model":
            fields["limits_cpus"] = "1"
        owner, name = parse_repo(s["repo"])
        source = await coolify_github_app() if owner.lower() == REPO_OWNER.lower() else None
        if source:  # class repos can be private: build them through Coolify's GitHub App
            uuid = await coolify.create_github_app(**{**fields, "github_app_uuid": source, "git_repository": f"{owner}/{name}"})
        else:
            uuid = await coolify.create_public_app(**fields)
        db.execute("update envs set app_uuid = ? where stack_id = ? and env = ?", (uuid, s["id"], e["env"]))
        made.append(e["env"])
    return f"Made apps for {', '.join(made)}" if made else "Already there"


async def step_settings(s, envs):
    k = KINDS[s["kind"]]
    for e in envs:
        values = {"TOOLKIT_URL": TOOLKIT_URL, "SECRET_KEY": e["secret_key"], "PORT": k["port"]}
        if s["toolkit_app_id"]:
            values |= {"TOOLKIT_APP_ID": s["toolkit_app_id"], "TOOLKIT_APP_SECRET": s["toolkit_app_secret"] or ""}
        if s["kind"] == "model":
            values |= {"OMP_NUM_THREADS": "1", "HF_HOME": "/models"}
        if s["database"]:
            if not e["db_uuid"]:
                made = await coolify.create_postgres(
                    project_uuid=s["project_uuid"], server_uuid=SERVER_UUID, environment_name=e["env"],
                    name=f"{e['address'].split('.')[0]}-db", limits_memory=f"{DB_MB}m", instant_deploy=True)
                db.execute("update envs set db_uuid = ?, db_url = ? where stack_id = ? and env = ?",
                           (made["uuid"], made.get("internal_db_url", ""), s["id"], e["env"]))
                e = env_row(s["id"], e["env"])
            if e["db_url"]:
                values["DATABASE_URL"] = e["db_url"]
        await coolify.set_envs(e["app_uuid"], values)
    names = "TOOLKIT_URL, SECRET_KEY, PORT" + (", TOOLKIT_APP_ID" if s["toolkit_app_id"] else "")
    return names + (" and DATABASE_URL" if s["database"] else "") + " set on every environment"


async def step_first_deploy(s, envs):
    dev = next(e for e in envs if e["env"] == "dev")
    if dev["deployment_uuid"]:
        return "Dev was deployed already"
    await deploy_env(s, dev)
    return "Dev is building"


SETUP = [step_project, step_environments, step_repository, step_applications, step_settings, step_first_deploy]


class StepFailed(Exception):
    pass


async def run_setup(stack_id: str) -> None:
    lock = locks.setdefault(stack_id, asyncio.Lock())
    async with lock:
        for n, step in enumerate(SETUP, 1):
            s = db.execute("select * from stacks where id = ?", (stack_id,)).fetchone()
            if s is None:
                return
            done = db.execute("select state from steps where stack_id = ? and n = ?", (stack_id, n)).fetchone()
            if done and done["state"] == "done":
                continue
            set_step(stack_id, n, "running")
            try:
                message = await step(s, env_rows(stack_id))
            except (StepFailed, CoolifyError, GitHubError) as e:
                set_step(stack_id, n, "failed", str(e))
                return
            except HTTPException as e:
                set_step(stack_id, n, "failed", str(e.detail))
                return
            set_step(stack_id, n, "done", message)


# ---------- deploys and what went wrong ----------

def problem_from_logs(text: str) -> str:
    t = text.lower()
    if "137" in t or "oomkilled" in t or "killed" in t:
        return "memory"
    if "401" in t and "huggingface" in t:
        return "hf_auth"
    if "404" in t and "huggingface" in t:
        return "hf_missing"
    return "crashed"


async def deploy_env(s: sqlite3.Row, e: sqlite3.Row) -> None:
    if not e["app_uuid"]:
        raise HTTPException(409, "Finish setup first")
    if e["status"] == "building":
        raise HTTPException(409, "It's building already")
    building = db.execute("select count(*) from envs where status = 'building'").fetchone()[0]
    if building:
        raise HTTPException(409, "Another build is running on the server. Try again in a minute")
    need = footprint(e, bool(s["database"]))
    if used_mb((e["stack_id"], e["env"])) + need > CAPACITY_MB:
        raise HTTPException(507, f"The server is full: {used_mb()} of {CAPACITY_MB} MB handed out."
                                 " Stop an environment you aren't using")
    dep = await coolify.deploy(e["app_uuid"])
    t = now()
    db.execute("update envs set status = 'building', problem = null, deployment_uuid = ?, deployed_at = ?,"
               " stopped_at = null, lease_until = ? where stack_id = ? and env = ?",
               (dep, iso(t), iso(t + timedelta(days=LEASE[e["env"]])), e["stack_id"], e["env"]))


async def refresh(stack_id: str) -> None:
    """Asks Coolify how building and running environments are doing."""
    for e in env_rows(stack_id):
        if e["status"] not in ("building", "running", "crashed") or not e["app_uuid"]:
            continue
        try:
            status, problem = e["status"], e["problem"]
            if e["status"] == "building":
                d = await coolify.deployment(e["deployment_uuid"])
                if d["status"] in ("failed", "cancelled-by-user"):
                    status, problem = "failed", "build"
                elif d["status"] != "finished":
                    continue
            a = await coolify.app(e["app_uuid"])
            if a is None:
                status, problem = "not deployed", "gone"
            elif status != "failed":
                if a["status"].startswith("running"):
                    status, problem = "running", None
                elif a["status"].startswith(("exited", "restarting")):
                    status, problem = "crashed", problem_from_logs(await coolify.logs(e["app_uuid"]))
            db.execute("update envs set status = ?, problem = ? where stack_id = ? and env = ?",
                       (status, problem, stack_id, e["env"]))
        except CoolifyError as err:
            log.warning("refresh %s/%s: %s", stack_id, e["env"], err)


# ---------- routes ----------

class StackIn(BaseModel):
    group: str
    name: str = Field(min_length=3, max_length=24)
    kind: str = "web"
    repo: str = Field("", max_length=200)  # empty asks us to make one, which waits for the GitHub App
    database: bool = False
    toolkit_app_id: str | None = Field(None, max_length=16)
    toolkit_app_secret: str | None = Field(None, max_length=128)


class EnvChange(BaseModel):
    memory_mb: int = Field(ge=256, le=ADMIN_MAX_MB)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/groups")
async def groups(who: Caller = Depends(caller)):
    """The caller's groups with their stacks, and how full the server is."""
    await sync_teams()
    who = Caller(who.email)  # again, now the teams are fresh
    groups_now = all_groups()
    visible = sorted(groups_now) if who.admin else sorted(who.groups)
    linked = db.execute("select login from links where email = ?", (who.email,)).fetchone()
    out = []
    for grp in visible:
        g = groups_now[grp]
        rows = db.execute("select * from stacks where grp = ? order by created_at", (grp,)).fetchall()
        for s in rows:
            await refresh(s["id"])
        out.append({"prefix": grp, "code": g["code"], "members": sorted(g["members"]),
                    "mine": grp in who.groups, "stacks": [stack_out(s) for s in rows],
                    "max_stacks": STACKS_PER_GROUP, "source": g["source"], "unlinked": g["unlinked"],
                    "people": people(g)})
    return {"groups": out, "capacity": capacity(), "admin": who.admin, "repo_owner": REPO_OWNER,
            "can_make_repos": github.ready, "kinds": KINDS, "domain": DOMAIN,
            "github": {"ready": github.ready, "can_link": github.can_link, "login": linked["login"] if linked else None,
                       "avatar": avatar(linked["login"]) if linked else None}}


@app.post("/stacks", status_code=201)
async def create_stack(body: StackIn, tasks: BackgroundTasks, who: Caller = Depends(caller)):
    groups_now = all_groups()
    if body.group not in groups_now or not who.can_see(body.group):
        raise HTTPException(404, "You aren't in that group")
    if body.kind not in KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(KINDS)}")
    if not NAME.fullmatch(body.name):
        raise HTTPException(422, "Use 3 to 24 lowercase letters, digits and dashes, starting with a letter")
    if body.repo and not parse_repo(body.repo):
        raise HTTPException(422, "repo must be owner/name or a github.com link")
    if not body.repo and (not github.ready or groups_now[body.group].get("source") != "github"):
        raise HTTPException(422, "Making a repo needs the class GitHub App and a GitHub team. Connect an existing repo")
    count = db.execute("select count(*) from stacks where grp = ?", (body.group,)).fetchone()[0]
    if count >= STACKS_PER_GROUP and not who.admin:
        raise HTTPException(409, f"A group can have {STACKS_PER_GROUP} stacks. Delete one first")
    if db.execute("select 1 from stacks where grp = ? and name = ?", (body.group, body.name)).fetchone():
        raise HTTPException(409, "Your group has a stack with that name")
    k = KINDS[body.kind]
    need = k["memory"] + (DB_MB if body.database else 0)
    if used_mb() + need > CAPACITY_MB:
        raise HTTPException(507, f"The server is full: {used_mb()} of {CAPACITY_MB} MB handed out."
                                 " New stacks open again when someone stops one")
    code = groups_now[body.group]["code"]
    sid = secrets.token_hex(4)
    known = db.execute("select project_uuid from stacks where grp = ? and project_uuid is not null",
                       (body.group,)).fetchone()
    db.execute("insert into stacks values (?,?,?,?,?,?,?,?,?,?,?)",
               (sid, body.group, body.name, body.kind, body.repo.strip(), int(body.database), body.toolkit_app_id,
                body.toolkit_app_secret, who.email, iso(now()), known[0] if known else None))
    for env, branch, suffix, _ in ENVS:
        db.execute("insert into envs(stack_id, env, branch, address, memory_mb, secret_key, status)"
                   " values (?,?,?,?,?,?, 'not deployed')",
                   (sid, env, branch, f"{code}-{body.name}{suffix}.{DOMAIN}", k["memory"], secrets.token_urlsafe(32)))
    tasks.add_task(run_setup, sid)
    return stack_out(stack_row(sid, who))


@app.get("/stacks/{stack_id}")
async def get_stack(stack_id: str, who: Caller = Depends(caller)):
    stack_row(stack_id, who)
    await refresh(stack_id)
    return stack_out(stack_row(stack_id, who)) | {"capacity": capacity()}


@app.post("/stacks/{stack_id}/setup", status_code=202)
async def rerun_setup(stack_id: str, tasks: BackgroundTasks, who: Caller = Depends(caller)):
    """Runs every step that isn't done, from the first one that failed."""
    stack_row(stack_id, who)
    if locks.get(stack_id) and locks[stack_id].locked():
        raise HTTPException(409, "Setup is running already")
    tasks.add_task(run_setup, stack_id)
    return {"started": True}


@app.post("/stacks/{stack_id}/envs/{env}/deploy", status_code=202)
async def deploy(stack_id: str, env: str, who: Caller = Depends(caller)):
    s = stack_row(stack_id, who)
    try:
        await deploy_env(s, env_row(stack_id, env))
    except CoolifyError as e:
        raise HTTPException(502, str(e)) from None
    return stack_out(s)


@app.post("/stacks/{stack_id}/envs/{env}/keep")
async def keep_running(stack_id: str, env: str, who: Caller = Depends(caller)):
    s, e = stack_row(stack_id, who), env_row(stack_id, env)
    if e["status"] not in ("running", "crashed"):
        raise HTTPException(409, "Only a running environment has a lease to renew")
    db.execute("update envs set lease_until = ? where stack_id = ? and env = ?",
               (iso(now() + timedelta(days=LEASE[env])), stack_id, env))
    return stack_out(s)


@app.post("/stacks/{stack_id}/envs/{env}/stop")
async def stop(stack_id: str, env: str, who: Caller = Depends(caller)):
    s, e = stack_row(stack_id, who), env_row(stack_id, env)
    if e["status"] in ("stopped", "not deployed"):
        return stack_out(s)
    await stop_env(e)
    return stack_out(s)


async def stop_env(e: sqlite3.Row) -> None:
    try:
        await coolify.stop(e["app_uuid"])
    except CoolifyError as err:
        raise HTTPException(502, str(err)) from None
    db.execute("update envs set status = 'stopped', stopped_at = ?, lease_until = null where stack_id = ? and env = ?",
               (iso(now()), e["stack_id"], e["env"]))


@app.post("/stacks/{stack_id}/envs/{env}/start")
async def start(stack_id: str, env: str, who: Caller = Depends(caller)):
    """A stopped environment starts on its last build; one that was never built is deployed."""
    s, e = stack_row(stack_id, who), env_row(stack_id, env)
    if e["status"] != "stopped":
        raise HTTPException(409, "It isn't stopped")
    if used_mb() + footprint(e, bool(s["database"])) > CAPACITY_MB:
        raise HTTPException(507, f"The server is full: {used_mb()} of {CAPACITY_MB} MB handed out")
    try:
        await coolify.start(e["app_uuid"])
    except CoolifyError as err:
        raise HTTPException(502, str(err)) from None
    db.execute("update envs set status = 'running', stopped_at = null, lease_until = ? where stack_id = ? and env = ?",
               (iso(now() + timedelta(days=LEASE[env])), stack_id, env))
    return stack_out(s)


@app.patch("/stacks/{stack_id}/envs/{env}")
async def change_env(stack_id: str, env: str, body: EnvChange, who: Caller = Depends(caller)):
    s, e = stack_row(stack_id, who), env_row(stack_id, env)
    most = ADMIN_MAX_MB if who.admin else KINDS[s["kind"]]["max"]
    if body.memory_mb > most:
        raise HTTPException(403, f"{s['kind'].capitalize()} stacks can have up to {most} MB. Ask a system admin for more")
    if e["status"] in ("building", "running", "crashed"):
        extra = body.memory_mb - e["memory_mb"]
        if extra > 0 and used_mb() + extra > CAPACITY_MB:
            raise HTTPException(507, f"The server is full: {used_mb()} of {CAPACITY_MB} MB handed out")
    if e["app_uuid"]:
        try:
            await coolify.update_app(e["app_uuid"], limits_memory=f"{body.memory_mb}m")
        except CoolifyError as err:
            raise HTTPException(502, str(err)) from None
    db.execute("update envs set memory_mb = ? where stack_id = ? and env = ?", (body.memory_mb, stack_id, env))
    return stack_out(s)


@app.delete("/stacks/{stack_id}", status_code=204)
async def delete_stack(stack_id: str, who: Caller = Depends(caller)):
    stack_row(stack_id, who)
    for e in env_rows(stack_id):
        try:
            if e["app_uuid"]:
                await coolify.delete_app(e["app_uuid"])
            if e["db_uuid"]:
                await coolify.delete_database(e["db_uuid"])
        except CoolifyError as err:
            raise HTTPException(502, f"{err}. Nothing else was deleted; try again") from None
        db.execute("update envs set app_uuid = null, db_uuid = null where stack_id = ? and env = ?", (stack_id, e["env"]))
    for table in ("steps", "envs"):
        db.execute(f"delete from {table} where stack_id = ?", (stack_id,))  # noqa: S608
    db.execute("delete from stacks where id = ?", (stack_id,))


@app.post("/sweep")
async def sweep(authorization: str = Header("")):
    """Run daily: stops environments past their lease, removes ones stopped for 30 days."""
    if not KIT_KEY or not hmac.compare_digest(authorization.encode(), f"Bearer {KIT_KEY}".encode()):
        raise HTTPException(401)
    t, stopped, removed = now(), [], []
    for e in db.execute("select * from envs").fetchall():
        name = f"{e['stack_id']}/{e['env']}"
        if e["status"] in ("running", "crashed") and e["lease_until"]:
            until = datetime.fromisoformat(e["lease_until"])
            if e["env"] == "production":
                until += timedelta(days=GRACE_DAYS)
            if until < t:
                await stop_env(e)
                stopped.append(name)
        elif e["status"] == "stopped" and e["stopped_at"] and e["app_uuid"]:
            if datetime.fromisoformat(e["stopped_at"]) + timedelta(days=DELETE_AFTER_DAYS) < t:
                # ponytail: Coolify's own scheduled backup of the database is the final copy; we don't take one here
                await coolify.delete_app(e["app_uuid"])
                if e["db_uuid"]:
                    await coolify.delete_database(e["db_uuid"])
                db.execute("update envs set app_uuid = null, db_uuid = null, db_url = null, deployment_uuid = null,"
                           " status = 'not deployed' where stack_id = ? and env = ?", (e["stack_id"], e["env"]))
                for n in (4, 5, 6):  # setup makes them again on the next run
                    db.execute("delete from steps where stack_id = ? and n = ?", (e["stack_id"], n))
                removed.append(name)
    return {"stopped": stopped, "removed": removed}


# ---------- linking GitHub ----------
# The kit sends the member to GitHub with a state that names them, signed with KIT_KEY, and
# brings the code back here. We keep their login, never their token.

def sign_state(email: str) -> str:
    ts = str(int(time.time()))
    mac = hmac.new(KIT_KEY.encode(), f"{email}|{ts}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{ts}.{mac}"


def state_ok(state: str, email: str) -> bool:
    ts, _, mac = state.partition(".")
    if not ts.isdigit() or time.time() - int(ts) > 600:
        return False
    good = hmac.new(KIT_KEY.encode(), f"{email}|{ts}".encode(), hashlib.sha256).hexdigest()[:32]
    return hmac.compare_digest(good, mac)


class LinkIn(BaseModel):
    code: str = Field(max_length=100)
    state: str = Field(max_length=100)


@app.get("/github/link")
async def github_link(who: Caller = Depends(caller)):
    if not github.can_link:
        raise HTTPException(503, "Linking GitHub isn't switched on yet")
    return {"url": github.authorize_url(sign_state(who.email), LINK_CALLBACK)}


@app.post("/github/callback")
async def github_callback(body: LinkIn, who: Caller = Depends(caller)):
    if not state_ok(body.state, who.email):
        raise HTTPException(400, "That link expired or was for someone else. Start again from the portal")
    try:
        login, picture = await github.login_for_code(body.code, LINK_CALLBACK)
    except GitHubError as e:
        raise HTTPException(502, str(e)) from None
    other = db.execute("select email from links where login = ? and email != ?", (login, who.email)).fetchone()
    if other:
        raise HTTPException(409, f"GitHub user {login} is linked to another member. Ask a system admin")
    db.execute("insert into links values (?,?,?) on conflict(email) do update set login = excluded.login,"
               " linked_at = excluded.linked_at", (who.email, login, iso(now())))
    save_avatar(login, picture)
    await sync_teams(force=True)
    groups = sorted(Caller(who.email).groups)
    return {"login": login, "groups": groups}


@app.get("/github/me")
async def github_me(who: Caller = Depends(caller)):
    """The signed-in member's GitHub login and picture, for the portal's sidebar. Cheap: no GitHub call."""
    row = db.execute("select login from links where email = ?", (who.email,)).fetchone()
    return {"login": row["login"] if row else None, "avatar": avatar(row["login"]) if row else None}


@app.delete("/github/link", status_code=204)
async def github_unlink(who: Caller = Depends(caller)):
    db.execute("delete from links where email = ?", (who.email,))


@app.post("/github/sync")
async def github_sync(who: Caller = Depends(caller)):
    if not who.admin:
        raise HTTPException(403, "System admins only")
    await sync_teams(force=True)
    return {"teams": db.execute("select count(*) from teams").fetchone()[0]}
