"""Password hashing, tokens, validators, rate limiting."""
import os, re, hmac, hashlib, secrets, time, threading, collections, base64
from . import config

# ---- passwords: scrypt (stdlib), per-user salt, constant-time verify -----------------------------------
_N, _R, _P = 2 ** 15, 8, 1

def hash_password(pw):
    salt = os.urandom(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32, maxmem=128 * 1024 * 1024)
    return "scrypt$%d$%d$%d$%s$%s" % (_N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())

def verify_password(pw, stored):
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        calc = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32, maxmem=128 * 1024 * 1024)
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except Exception:
        return False

_DUMMY = None
def dummy_verify(pw):
    """Burn the same CPU for unknown accounts so timing doesn't reveal which emails exist."""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password("dummy-password-for-timing")
    verify_password(pw, _DUMMY)

COMMON = {"password", "password1", "1234567890", "qwertyuiop", "letmein123", "iloveyou12", "admin12345", "welcome123", "dealerbot1", "changeme123"}

def password_problem(pw, email="", name=""):
    if not isinstance(pw, str) or len(pw) < config.MIN_PASSWORD:
        return f"password must be at least {config.MIN_PASSWORD} characters"
    if len(pw) > 200:
        return "password is too long (max 200)"
    low = pw.lower()
    if low in COMMON or len(set(low)) < 4:
        return "password is too easy to guess"
    if email and low == email.lower():
        return "password can't be your email"
    return None

# ---- tokens ----------------------------------------------------------------------------------------------
def new_token(n=32):
    return secrets.token_urlsafe(n)

def token_hash(t):
    return hashlib.sha256(t.encode()).hexdigest()

def new_id(prefix):
    return prefix + secrets.token_hex(10)

def eq(a, b):
    return hmac.compare_digest((a or "").encode(), (b or "").encode())

# ---- validators -----------------------------------------------------------------------------------------
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
TEXT_RE = re.compile(r"^[\w .,&'()/+#!:@-]{1,120}$", re.U)
BRAND_RE = re.compile(r"^[\w .&'-]{1,40}$", re.U)
CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

class Invalid(Exception):
    def __init__(self, *details):
        self.details = list(details)

def clean_text(v, field, maxlen=200, required=False, multiline=False):
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise Invalid(f"{field}: text expected")
    v = CTRL_RE.sub("", v).strip()
    if not multiline:
        v = re.sub(r"\s+", " ", v)
    if required and not v:
        raise Invalid(f"{field}: required")
    if len(v) > maxlen:
        raise Invalid(f"{field}: too long (max {maxlen})")
    return v

def clean_email(v, field="email", required=True):
    v = clean_text(v, field, 254, required).lower() if v else ""
    if not v and not required:
        return ""
    if not EMAIL_RE.match(v) or ".." in v:
        raise Invalid(f"{field}: not a valid email address")
    return v

def clean_phone(v, field="phone"):
    v = clean_text(v, field, 40)
    if not v:
        return ""
    digits = re.sub(r"\D", "", v)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        raise Invalid(f"{field}: expected a 10-digit US phone number")
    return "+1" + digits

# ---- rate limiting (sliding window, in-memory, per process) ---------------------------------------------
class Limiter:
    def __init__(self):
        self.h = collections.defaultdict(collections.deque)
        self.lock = threading.Lock()
        self.last_gc = time.time()

    def hit(self, key, limit, window):
        """Record a hit; returns (allowed, retry_after_seconds)."""
        t = time.time()
        with self.lock:
            if t - self.last_gc > 300:
                for k in [k for k, d in self.h.items() if not d or t - d[-1] > 3600]:
                    del self.h[k]
                self.last_gc = t
            d = self.h[key]
            while d and t - d[0] > window:
                d.popleft()
            if len(d) >= limit:
                return False, max(1, int(window - (t - d[0])) + 1)
            d.append(t)
            return True, 0

    def count(self, key, window):
        t = time.time()
        with self.lock:
            d = self.h.get(key)
            if not d:
                return 0
            return sum(1 for x in d if t - x <= window)

    def clear(self, key):
        with self.lock:
            self.h.pop(key, None)

    def reset_all(self):
        with self.lock:
            self.h.clear()

LIMITER = Limiter()
