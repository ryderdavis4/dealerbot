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
