"""The class GitHub App: read the org's teams, link members, make repos.

Signs in as the app with a short JWT from GITHUB_PRIVATE_KEY, then uses an installation token
for the org. Members link their GitHub login once through the app's OAuth flow; their own token
is used for one call (who are you?) and then dropped.
"""

import os
import time
from urllib.parse import urlencode

import httpx
import jwt

API = os.environ.get("GITHUB_API_URL", "https://api.github.com")  # changed only to point at a stand-in
WEB = os.environ.get("GITHUB_WEB_URL", "https://github.com")


class GitHubError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class GitHub:
    def __init__(self, app_id: str, client_id: str, client_secret: str, private_key: str, org: str,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.app_id, self.client_id, self.client_secret, self.org = app_id, client_id, client_secret, org
        # Coolify keeps a pasted .pem's line breaks as \n in one line; put them back
        self.private_key = private_key.replace("\\n", "\n").strip()
        self.http = httpx.AsyncClient(timeout=20, transport=transport,
                                      headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        self._token: tuple[str, float] | None = None

    @property
    def ready(self) -> bool:
        return bool(self.app_id and self.private_key and self.org)

    @property
    def can_link(self) -> bool:
        return self.ready and bool(self.client_id and self.client_secret)

    async def call(self, method: str, url: str, token: str | None = None, **kw):
        headers = {"Authorization": f"Bearer {token or await self.installation_token()}"}
        try:
            r = await self.http.request(method, url if url.startswith("http") else API + url, headers=headers, **kw)
        except httpx.HTTPError as e:
            raise GitHubError(0, f"Couldn't reach GitHub ({type(e).__name__})") from None
        if r.status_code >= 400:
            try:
                msg = r.json().get("message", r.reason_phrase)
            except ValueError:
                msg = r.reason_phrase
            raise GitHubError(r.status_code, f"GitHub said {r.status_code}: {msg}")
        return r.json() if r.content else {}

    def app_jwt(self) -> str:
        now = int(time.time())
        return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": self.app_id}, self.private_key, algorithm="RS256")

    async def installation_token(self) -> str:
        if self._token and self._token[1] > time.time() + 300:
            return self._token[0]
        app = self.app_jwt()
        inst = await self.call("GET", f"/orgs/{self.org}/installation", token=app)
        t = await self.call("POST", f"/app/installations/{inst['id']}/access_tokens", token=app)
        self._token = (t["token"], time.time() + 3000)  # GitHub gives an hour
        return t["token"]

    async def pages(self, path: str) -> list[dict]:
        out, page = [], 1
        while True:
            batch = await self.call("GET", path, params={"per_page": 100, "page": page})
            out += batch
            if len(batch) < 100:
                return out
            page += 1

    async def teams(self) -> list[dict]:
        """Every team with its members' logins."""
        teams = []
        for t in await self.pages(f"/orgs/{self.org}/teams"):
            members = await self.pages(f"/orgs/{self.org}/teams/{t['slug']}/members")
            teams.append({"slug": t["slug"], "name": t["name"], "logins": sorted(m["login"].lower() for m in members),
                          "avatars": {m["login"].lower(): m.get("avatar_url", "") for m in members}})
        return teams

    # ---------- linking a member ----------
    def authorize_url(self, state: str, redirect_uri: str) -> str:
        return f"{WEB}/login/oauth/authorize?" + urlencode(
            {"client_id": self.client_id, "state": state, "redirect_uri": redirect_uri, "allow_signup": "false"})

    async def login_for_code(self, code: str, redirect_uri: str) -> tuple[str, str]:
        """Swaps the OAuth code for a user token, asks whose it is, and forgets the token. Gives login and avatar."""
        try:
            r = await self.http.post(f"{WEB}/login/oauth/access_token", headers={"Accept": "application/json"},
                                     data={"client_id": self.client_id, "client_secret": self.client_secret,
                                           "code": code, "redirect_uri": redirect_uri})
            data = r.json()
        except (httpx.HTTPError, ValueError):
            raise GitHubError(0, "Couldn't reach GitHub") from None
        if "access_token" not in data:
            raise GitHubError(400, data.get("error_description") or "GitHub didn't accept that sign-in. Try again")
        user = await self.call("GET", "/user", token=data["access_token"])
        return user["login"].lower(), user.get("avatar_url", "")

    # ---------- repos ----------
    async def repo_exists(self, name: str) -> bool:
        try:
            await self.call("GET", f"/repos/{self.org}/{name}")
            return True
        except GitHubError as e:
            if e.status == 404:
                return False
            raise

    async def make_repo(self, name: str, team_slug: str, description: str) -> list[str]:
        """Makes org/name with main, dev and staging, and gives the team write access. Safe to run again."""
        done = []
        if not await self.repo_exists(name):
            await self.call("POST", f"/orgs/{self.org}/repos", json={
                "name": name, "description": description, "private": True, "auto_init": True,
                "has_wiki": False, "delete_branch_on_merge": True})
            done.append("made the repo")
        main = await self.call("GET", f"/repos/{self.org}/{name}/git/ref/heads/main")
        for branch in ("dev", "staging"):
            try:
                await self.call("POST", f"/repos/{self.org}/{name}/git/refs",
                                json={"ref": f"refs/heads/{branch}", "sha": main["object"]["sha"]})
                done.append(f"branch {branch}")
            except GitHubError as e:
                if e.status != 422:  # 422: it exists already
                    raise
        await self.call("PUT", f"/orgs/{self.org}/teams/{team_slug}/repos/{self.org}/{name}", json={"permission": "push"})
        return done
