# Dealer Bot: Render deployment

One Render **web service** (Python 3.13, standard library only) serves the marketing site, `/app/`, `/gm/` and the JSON API,
and runs the scheduler in-process. SQLite and all tenant data live on a Render persistent disk at `/var/data`.

## Layout
- `dealer-bot-data/dealerbot/`: server (`server.py`), API, scheduler. `dealer-bot-data/tests/`: unit tests.
- `dealer-bot-site/`: static front end.
- `seed/tenants/`: data copied onto the disk on first boot (the demo tenant plus the key-protected private store).
- `scripts/start.sh`: Render start command. Runs `scripts/seed_data.py`, then the server.
- `render.yaml`: Render Blueprint.

## Runtime behavior
- Binds `0.0.0.0:$PORT` when `PORT` is set (Render) and `127.0.0.1:8088` locally by default. Override with `HOST`/`DEALERBOT_BIND` and `DEALERBOT_PORT`.
- `DEALERBOT_DATA_DIR` (default `/var/data`) holds `dealerbot.db`, `tenants/`, `jobs/`, `pricing_state/` and `state/`.
- Seeding is idempotent: tenant folders that already exist on the disk are never overwritten. `/var/data/.seeded` logs each seed.
- Health check: `GET /api/v2/health`.
- The private store `stevens-creek-chevrolet` is hidden and returns 404 unless the request carries its review key
  (the site sends it from the `?store=...&key=...` link). Only the SHA-256 of the key is stored, in `config.json`.

## Deploy steps
1. Create a **private** GitHub repo and push this folder (`git remote add origin <url> && git push -u origin main`).
2. In Render choose **New > Blueprint** and pick the repo. Render reads `render.yaml`: web service `dealerbot`, Starter plan, 1 GB disk at `/var/data`.
3. When prompted, fill in the `sync: false` variables. `DEALERBOT_SECRET_KEY` is required. Generate it with
   `python3 -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`,
   store it somewhere safe and never change it, because it encrypts saved dealer credentials. Leave the email/SMS providers empty to keep sending OFF.
4. Deploy manually (autoDeploy is off), then check `https://<service>.onrender.com/api/v2/health`.
5. Optional: attach a custom domain, then set `DEALERBOT_DOMAIN`.

Keep `numInstances: 1` (SQLite and the in-process scheduler). Never commit `.env`, keys or database files.

## Local run
    PORT=8099 HOST=0.0.0.0 DEALERBOT_DATA_DIR=$(mktemp -d) bash scripts/start.sh
    cd dealer-bot-data && python3 -m unittest discover -s tests -p 'test_*.py'

## White-label dealer platform (`/signup/`, `/s/<store>/`)

- `/signup/`: 7-step self-serve onboarding (sign up, brand, VinSolutions, vAuto, DMS, authorize, go live). Progress is saved per store, and the GM can sign in again to resume.
- `/s/<store>/`: the branded store workspace (overview, approval inbox, bot workers, action log, connect tools, branding, billing, usage). A store can also be served at `/` on a mapped custom domain or `<subdomain>.$DEALERBOT_DOMAIN`.
- Code: `dealer-bot-data/dealerbot/wl/`. Pages: `dealer-bot-site/wl/`, `dealer-bot-site/signup/`. Seed stores: `seed/wl/`.
- Isolation: every store has its own data dir (`$DATA_DIR/wl/tenants/<id>/`). The server resolves the store from the credential (store session token or private review key), never from the URL alone. A cross-store request returns 404.
- Credentials: encrypted with AES-256-GCM. Each store has its own key (HKDF from the master key), and the AAD binds each value to its store and tool. Credentials are never echoed back.
- Sign-in codes (2FA): each tool step (and the store's Connect tools page) has a "Sign-in codes (2FA)" choice saved per store and per tool (`twofa.json`): (1) stay signed in on a trusted device (recommended for the pilot), (2) a dedicated bot user with an authenticator app, whose setup key (TOTP secret) is stored with the same per-store, per-tool AES-256-GCM encryption (slot `<tool>_totp`) and is never returned, shown or logged, or (3) official vendor access (not available yet). TOTP is RFC 6238 in `dealerbot/wl/twofa.py` (stdlib). Today it powers only the "Test code" check (6-digit code + seconds left); no live login uses it, and Dealer Bot never bypasses or disables a vendor's 2FA. Tests: `python3 -m unittest tests.test_twofa`.
- Safe mode: workers use the dry-run adapter only. Every action is a draft that a named manager approves, and nothing executes (`DEALERBOT_SENDING_ENABLED=0`). Automation toggles default to OFF.
- Billing (optional): set `STRIPE_SECRET_KEY`, `STRIPE_PRICE_ID` and `STRIPE_WEBHOOK_SECRET` (webhook: `POST /api/wl/billing/webhook`). Without them the page shows "Billing not configured – test mode" and no network call is made. Pilot and demo stores stay inactive. Optional: `DEALERBOT_PLAN_PRICE_LABEL`.
- Tests: `cd dealer-bot-data && python3 -m unittest tests.test_wl`. Run each test file on its own, because the files share a single-process harness.
- Free plan: the data dir resets on restart, which wipes signups, sessions and usage logs. Persistent storage requires a paid disk or a database.
