# Shared toolkit: USSD, SMS, storage, email and payments for class projects

One USSD short code (`*920*260#`, through Nalo) shared by several class projects. People dial it and see a menu of team apps. When they pick one, the gateway passes the rest of the session to that team's own endpoint.

**Teams: start at https://kit.asumics.online.** The portal has the full docs, and everyone in the class already has access. You don't need to touch this repo.

1. Sign in with your class email. We send you a 6-digit code.
2. Add your app and tick what it uses: SMS, storage, email, payments, or a USSD endpoint. You get an app ID and a secret, and you can come back for them any time. If a secret leaks, press **New secret** on the app and the old one stops working.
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
- Every USSD callback and every call an app's backend makes (SMS, email, storage) goes in a request log, kept 14 days, with the status, the time it took and what went wrong in plain words. Members see their own on the Logs page. Calls with a wrong secret aren't logged, so the log only ever shows an app's real owner.
- Emails the kit sends live in `gateway/emails.py`: one shared layout (works in email clients, light and dark, with a plain-text part) and a function per message. Preview them all with `python -m gateway.emails /tmp/emails`. Sign-in codes use it now; the lease, stopped, build-failed and GitHub-linked messages are ready for compute to send.
- Members can delete an app. Its menu number, stored files (from R2 too) and history go with it.

### Compute

```
Portal ─▶ kit /api/compute/... ─▶ compute (KIT_KEY, X-Member) ─▶ Coolify API (COOLIFY_TOKEN)
```

`compute/` is a small service of its own, so the Coolify token never sits in the public kit. Only the kit calls it. It runs group projects as stacks: one repo with `dev`, `staging` and `main` branches, deployed as three Coolify apps at `<code>-<name>-dev`, `<code>-<name>-staging` and `<code>-<name>` on the domain. The kit never makes DNS records; a wildcard record covers the addresses.

- Setup is six steps (project, environments, repository, applications, settings, first deploy). Each checks what's there before making anything, so a failed step is fixed and setup is run again.
- Limits: 2 stacks a group, one build at a time on the server, and no new stack or deploy once running environments would pass `CAPACITY_MB`. Web and compose start at 512 MB (members can raise to 1 GB), models at 1 GB (up to 2 GB). More needs a system admin.
- Leases: dev and staging run 7 days from the last deploy or Keep running, production 30. A lapsed production lease gets 3 more weeks. `POST /sweep` stops what's past its lease and removes apps stopped for 30 days; run it daily as a Coolify scheduled task: `curl -fsX POST -H "Authorization: Bearer $KIT_KEY" localhost:8000/sweep`.
- Groups come from the org's GitHub teams through the class GitHub App (refreshed every 10 minutes). Each member links GitHub once from the Stacks page; compute keeps their username, never their token. A team's code for addresses is made from its name (`nlp-group-3` becomes `nlp3`) and never changes once given. `CLASS_GROUPS` still adds groups by hand, and its code wins for a team of the same name.
- A team stack can get a new private repo, `ASU-MICS-2028/<team>-<name>`, with `main`, `dev` and `staging`, and the team gets push access. Class repos build through Coolify's own GitHub App for the org, found by its organisation.
- `compute/fake_coolify.py` answers like Coolify, for the tests and for trying the portal locally.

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
| `PAYMENT_API_KEY` | Votex365 partner key. `vxp_test_…` opens a simulated checkout and no money moves; `vxp_live_…` takes real money, paid out to whoever owns the Votex account. Apps with payments switched on call `POST /api/apps/<id>/payments`. |
| `PAYMENT_WEBHOOK_SIGNING_SECRET` | The `whsec_…` for the same mode. In the Votex dashboard, set the webhook URL to `https://kit.asumics.online/api/payments/webhook`. Payments are off until both are set. |
| `PAYMENT_API_URL` | Default `https://utilities.votex365.com/api/v1/partner`. |
| `EMAIL_DAILY_LIMIT` | Email recipients each app can send to per day (UTC). Default: 100. |
| `SMS_DAILY_LIMIT` | SMS each app can send per day (UTC), so one team can't burn the credit. Default: 50. |
| `ALLOW_PRIVATE_URLS` | `1` allows `http://` and private addresses. Local development only. |
| `COMPUTE_URL`, `COMPUTE_KEY` | The compute service's internal address and the key it expects. Stacks are off until both are set. |

Compute (`compute/Dockerfile`, no public domain):

| Variable | Purpose |
|---|---|
| `KIT_KEY` | Same value as the kit's `COMPUTE_KEY`. |
| `COOLIFY_URL`, `COOLIFY_TOKEN` | `https://server.asumics.online` and an API token with read, write and deploy. Keep the token in Coolify's settings only. |
| `COOLIFY_SERVER_UUID` | The server stacks run on (`asumics-apps`), never `localhost`. |
| `CLASS_GROUPS` | One group per line: `<repo prefix> <code>: email, email`, e.g. `nlp-group-3 nlp3: a@ashesi.edu.gh, b@ashesi.edu.gh`. (Not `GROUPS`: bash keeps that name for itself.) |
| `ADMIN_EMAILS` | System admins, comma-separated. They see every group and can set memory up to 4 GB. |
| `CAPACITY_MB` | Memory that running environments may take in all. Default 6144 of the server's 8192. |
| `DOMAIN`, `REPO_OWNER`, `TOOLKIT_URL` | Defaults `asumics.online`, `ASU-MICS-2028`, `https://kit.asumics.online`. |
| `GITHUB_APP_ID`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_PRIVATE_KEY` | The class GitHub App (members: read; administration and contents: read and write). Only on compute, never on the kit. The key is the whole `.pem`. Its callback is `https://kit.asumics.online/api/github/callback`. |
| `COOLIFY_GITHUB_APP_UUID` | Optional. Coolify's GitHub App to build class repos with; by default the one whose organisation is `REPO_OWNER`. |
| `COMPUTE_DB` | Default `/data/compute.db`. |

## Development

```bash
# the gateway, on port 8000
DB_PATH=./dev.db ALLOW_PRIVATE_URLS=1 \
  uv run --python 3.12 --with-requirements requirements.txt uvicorn gateway.main:app --reload
uv run --python 3.12 --with-requirements requirements.txt --with pytest pytest -q

# compute against the fake Coolify (builds take 6 s; "broken" or "oom" in a repo name fails on purpose)
FAKE_BUILD_SECONDS=6 uvicorn compute.fake_coolify:app --port 8100
COMPUTE_DB=./compute.db KIT_KEY=dev COOLIFY_URL=http://127.0.0.1:8100 COOLIFY_TOKEN=fake-token \
  CLASS_GROUPS='nlp-group-3 nlp3: you@ashesi.edu.gh' uvicorn compute.app:app --port 8200
# then start the gateway with COMPUTE_URL=http://127.0.0.1:8200 COMPUTE_KEY=dev

# the portal, on port 5173, passing API calls to the gateway
cd web && npm ci && npm run dev
# or build it once, and the gateway serves it on port 8000
cd web && npm run build
```
