"""Dealer Bot platform configuration. Everything comes from environment variables; nothing secret is hardcoded."""
import os, time, threading, contextlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("DEALERBOT_DATA_DIR", ROOT)
DB_PATH = os.environ.get("DEALERBOT_DB", os.path.join(DATA_DIR, "data", "dealerbot.db"))
VERSION = "1.0.0"

def env(name, default=""):
    return os.environ.get(name, default)

def env_bool(name, default=False):
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")

# --- clock (tests may override) -------------------------------------------------------------------------
_offset = float(os.environ.get("DEALERBOT_CLOCK_OFFSET", "0") or 0)
_fixed = [None]

_tl = threading.local()

def now():
    t = getattr(_tl, "fixed", None)          # per-thread clock (used only to seed the fictional DEMO timeline)
    if t is not None:
        return t
    return _fixed[0] if _fixed[0] is not None else time.time() + _offset

@contextlib.contextmanager
def thread_clock(ts):
    old = getattr(_tl, "fixed", None)
    _tl.fixed = ts
    try:
        yield
    finally:
        _tl.fixed = old

DEMO_TENANTS = {"example-motors"}          # fictional; regenerated, so kept out of the tamper-evident audit chain

def set_fixed_now(ts):
    """Test hook: freeze the platform clock (None to unfreeze)."""
    _fixed[0] = ts

# --- limits ---------------------------------------------------------------------------------------------
SESSION_TTL = 14 * 24 * 3600
INVITE_TTL = 7 * 24 * 3600
MIN_PASSWORD = 10
MAX_JSON_BODY = 64 * 1024
MAX_INTAKE_BODY = 256 * 1024
MAX_EMAIL_BODY = 1024 * 1024
DRAFT_APPROVAL_TTL = 24 * 3600          # approved-but-undelivered drafts expire after this
SYNC_INTERVAL = 6 * 3600                # live tenants re-sync every 6 h
DEFAULT_TZ = "America/Los_Angeles"      # plan default: PT if unknown; each tenant can change it
US_TZS = ["America/Los_Angeles", "America/Denver", "America/Phoenix", "America/Chicago", "America/New_York",
          "America/Anchorage", "Pacific/Honolulu"]

# --- delivery providers (OFF unless configured) ---------------------------------------------------------
def email_provider():
    return env("DEALERBOT_EMAIL_PROVIDER").strip().lower()      # "", smtp, resend, sendgrid, fake

def sms_provider():
    return env("DEALERBOT_SMS_PROVIDER").strip().lower()        # "", twilio, fake

def sending_enabled():
    """Second, independent kill switch for REAL providers. Fake/test outbox ignores it."""
    return env_bool("DEALERBOT_SENDING_ENABLED", False)

def secure_cookies_forced():
    return env_bool("DEALERBOT_FORCE_SECURE_COOKIES", False)
