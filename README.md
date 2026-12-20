# Shared toolkit: USSD, SMS, storage and email for class projects

One USSD short code (`*920*260#`, through Nalo) shared by several class projects. People dial it and see a menu of team apps. When they pick one, the gateway passes the rest of the session to that team's own endpoint.

**Teams: start at https://kit.asumics.online.** The portal has the full docs, and everyone in the class already has access. You don't need to touch this repo.

1. Sign in with your class email. We send you a 6-digit code.
2. Add your app and tick what it uses: SMS, storage, email, or a USSD endpoint. You get an app ID and a secret, and you can come back for them any time. If a secret leaks, press **New secret** on the app and the old one stops working.
3. For USSD, test it in the simulator with your app ID. Then pick a free menu number and it's live. People can also dial straight to you with `*920*260*N#`.

You can keep an existing Africa's Talking or Nalo endpoint as it is; pick its format when you add the app.

## How it works

```
Phone ─▶ Nalo ─▶ POST /ussd/nalo/<token> ─▶ root menu (apps with a number)
                                          └▶ the chosen app's URL, in its format, signed with its secret
```

- `gateway/main.py` holds everything: the Nalo adapter, the session router, the per-app formats (`gateway`, `africastalking`, `nalo`), sign-in, and the portal API.
- `web/` holds the portal, a React app (Vite, TypeScript). It builds into `gateway/static/app`, and the gateway returns its page for `/`, `/sign-in`, `/docs` and `/console/...`. The Dockerfile builds it, so the image always has it.
- `gateway/static/agent.md` is the agent prompt, served at `/agent.md`.
- Apps are stored in SQLite at `DB_PATH` on a volume. Sessions are kept in memory, so run one instance only.
- There is no admin page. Members switch things on for their own apps, up to 5 apps each, and the daily limits below apply to each app. To shut someone out, take them off `CLASS_MEMBERS` and restart: their sign-in and all their apps stop working.
- The portal only accepts public `https` URLs, so the gateway can't be pointed at internal addresses on the server.

## Settings

| Variable | Purpose |
|---|---|
| `NALO_PATH_TOKEN` | Random token in the callback URL given to Nalo (`/ussd/nalo/<token>`). Nalo doesn't sign its requests, so this token is what stops other people from posting fake sessions with any phone number. |
| `CLASS_MEMBERS` | Who can sign in. One person per line, with any of their email addresses (names and other text are ignored, so you can paste a table). Sign-in stays off if a line has more than 4 addresses, because that means the line breaks were lost. This is personal data: keep it in the host's settings, never in this repo. Sign-in also needs the email settings below. |
| `SERVICE_CODE` | `*920*260#`. Enables direct dial (`*920*260*N#`). |
| `DB_PATH` | Default `/data/kit.db`. |
| `MENU_TITLE` | First line of the root menu. Default: `Choose a service`. |
| `APP_TIMEOUT_SECONDS` | How long to wait for an app. Default: 4. |
| `DEBUG_NALO` | `1` logs the shape of each Nalo request (field names, `MSGTYPE`, `USERDATA`), never the phone number. |
| `NALO_SMS_API_KEY` | Nalo SMS key. Apps with SMS switched on send SMS with `POST /api/apps/<id>/sms` and their `X-App-Secret`. |
| `NALO_SMS_SENDER_ID` | Approved Nalo sender ID. SMS is off until both are set. |
| `R2_ENDPOINT` | Cloudflare R2 S3 endpoint, `https://<account>.r2.cloudflarestorage.com`. |
| `R2_BUCKET` | Bucket name. Each app's files go under `toolkit/<app_id>/`. |
| `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | R2 API token with read and write on that bucket. Storage is off until all four R2 settings are set. |
| `STORAGE_QUOTA_MB` | Storage each app can use. Default: 100. Files are capped at 10 MB. |
| `VMS_API_KEY` | VMS (Votex) email API key. Apps with email switched on send HTML email with `POST /api/apps/<id>/email` and their `X-App-Secret`. |
| `EMAIL_DOMAINS` | Comma-separated domains verified in VMS that apps may send from, e.g. `asumics.online`. The first is the default (`no-reply@`). Email is off until this and `VMS_API_KEY` are set. |
| `EMAIL_DAILY_LIMIT` | Email recipients each app can send to per day (UTC). Default: 100. |
| `SMS_DAILY_LIMIT` | SMS each app can send per day (UTC), so one team can't burn the credit. Default: 50. |
| `ALLOW_PRIVATE_URLS` | `1` allows `http://` and private addresses. Local development only. |

## Development

```bash
# the gateway, on port 8000
DB_PATH=./dev.db ALLOW_PRIVATE_URLS=1 \
  uv run --python 3.12 --with-requirements requirements.txt uvicorn gateway.main:app --reload
uv run --python 3.12 --with-requirements requirements.txt --with pytest pytest -q

# the portal, on port 5173, passing API calls to the gateway
cd web && npm ci && npm run dev
# or build it once, and the gateway serves it on port 8000
cd web && npm run build
```
