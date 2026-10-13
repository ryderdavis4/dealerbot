"""Imported first by server.py. On a real host every writable path lives under ONE data directory (a persistent disk/volume):
set DEALERBOT_DATA_DIR=/data and everything else defaults beneath it. Any individually set variable still wins.
Also accepts the platform's PORT (Render/Fly/Heroku-style) when DEALERBOT_PORT is not set."""
import os

def apply():
    d = os.environ.get("DEALERBOT_DATA_DIR")
    if os.environ.get("PORT") and not os.environ.get("DEALERBOT_PORT"):
        os.environ["DEALERBOT_PORT"] = os.environ["PORT"]
    if not d:
        return
    defaults = {
        "DEALERBOT_DB": os.path.join(d, "dealerbot.db"),
        "DEALERBOT_TENANTS_DIR": os.path.join(d, "tenants"),
        "DEALERBOT_JOBS_DIR": os.path.join(d, "jobs"),
        "DEALERBOT_PRICING_STATE": os.path.join(d, "pricing_state"),
        "DEALERBOT_CONNECT_STATE": os.path.join(d, "state", "connect"),
        "DEALERBOT_SECRET_KEY_FILE": os.path.join(d, "state", "secret.key"),
        "DEALERBOT_VIN_DATA": os.path.join(d, "tenants"),
        "DEALERBOT_HOSTS_STATE": os.path.join(d, "state", "hosts"),
    }
    for k, v in defaults.items():
        os.environ.setdefault(k, v)
    for k in ("DEALERBOT_TENANTS_DIR", "DEALERBOT_JOBS_DIR", "DEALERBOT_PRICING_STATE", "DEALERBOT_CONNECT_STATE", "DEALERBOT_HOSTS_STATE"):
        os.makedirs(os.environ[k], exist_ok=True)
    os.makedirs(os.path.join(d, "data"), exist_ok=True)
    os.makedirs(os.path.dirname(os.environ["DEALERBOT_DB"]), exist_ok=True)

apply()
