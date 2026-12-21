"""The few Coolify API calls compute needs (Coolify v4, /api/v1, bearer token).

Paths and fields come from Coolify's own openapi.json. Every call raises CoolifyError with
Coolify's words, so a failed setup step can say what went wrong.
"""

import httpx


class CoolifyError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Coolify:
    def __init__(self, url: str, token: str, transport: httpx.AsyncBaseTransport | None = None):
        self.http = httpx.AsyncClient(base_url=url.rstrip("/") + "/api/v1", timeout=30, transport=transport,
                                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})

    async def call(self, method: str, path: str, **kw):
        try:
            r = await self.http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise CoolifyError(0, f"Couldn't reach Coolify ({type(e).__name__})") from None
        if r.status_code >= 400:
            try:
                data = r.json()
                msg = data.get("message") or data.get("error") or r.reason_phrase
                if isinstance(data.get("errors"), dict):  # Laravel validation errors
                    msg += ": " + "; ".join(f"{k} {' '.join(v)}" for k, v in data["errors"].items())
            except ValueError:
                msg = r.reason_phrase
            raise CoolifyError(r.status_code, f"Coolify said {r.status_code}: {msg}")
        return r.json() if r.content else {}

    # projects and environments
    async def projects(self) -> list[dict]:
        return await self.call("GET", "/projects")

    async def create_project(self, name: str, description: str) -> str:
        return (await self.call("POST", "/projects", json={"name": name, "description": description}))["uuid"]

    async def environments(self, project: str) -> list[dict]:
        return await self.call("GET", f"/projects/{project}/environments")

    async def create_environment(self, project: str, name: str) -> None:
        await self.call("POST", f"/projects/{project}/environments", json={"name": name})

    # applications
    async def create_public_app(self, **fields) -> str:
        return (await self.call("POST", "/applications/public", json=fields))["uuid"]

    async def create_github_app(self, **fields) -> str:
        return (await self.call("POST", "/applications/private-github-app", json=fields))["uuid"]

    async def app(self, uuid: str) -> dict | None:
        try:
            return await self.call("GET", f"/applications/{uuid}")
        except CoolifyError as e:
            if e.status == 404:
                return None
            raise

    async def update_app(self, uuid: str, **fields) -> None:
        await self.call("PATCH", f"/applications/{uuid}", json=fields)

    async def set_envs(self, uuid: str, values: dict[str, str]) -> None:
        data = [{"key": k, "value": v, "is_preview": False} for k, v in values.items()]
        await self.call("PATCH", f"/applications/{uuid}/envs/bulk", json={"data": data})

    async def deploy(self, uuid: str) -> str:
        r = await self.call("POST", "/deploy", params={"uuid": uuid, "force": "false"})
        return r["deployments"][0]["deployment_uuid"]

    async def deployment(self, uuid: str) -> dict:
        return await self.call("GET", f"/deployments/{uuid}")

    async def logs(self, uuid: str, lines: int = 100) -> str:
        return (await self.call("GET", f"/applications/{uuid}/logs", params={"lines": lines})).get("logs", "")

    async def stop(self, uuid: str) -> None:
        await self.call("POST", f"/applications/{uuid}/stop")

    async def start(self, uuid: str) -> None:
        await self.call("POST", f"/applications/{uuid}/start")

    async def delete_app(self, uuid: str) -> None:
        try:
            await self.call("DELETE", f"/applications/{uuid}", params={
                "delete_configurations": "true", "delete_volumes": "true", "docker_cleanup": "true",
                "delete_connected_networks": "true"})
        except CoolifyError as e:
            if e.status != 404:  # already gone is fine
                raise

    async def github_apps(self) -> list[dict]:
        return await self.call("GET", "/github-apps")

    # databases
    async def create_postgres(self, **fields) -> dict:
        return await self.call("POST", "/databases/postgresql", json=fields)

    async def delete_database(self, uuid: str) -> None:
        try:
            await self.call("DELETE", f"/databases/{uuid}", params={"delete_volumes": "true", "docker_cleanup": "true"})
        except CoolifyError as e:
            if e.status != 404:
                raise
