"""Credential vault: AES-256-GCM, server-side key, per-tenant files, AAD binds ciphertext to (tenant, connector).
Secrets are NEVER returned by any API, never logged, never put in URLs. Only `connectors.credentials_for()` may call open_secret()."""
import os, json, base64, secrets, threading, re, tempfile, time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE = os.environ.get("DEALERBOT_CONNECT_STATE") or os.path.join(ROOT, "state", "connect")
KEY_FILE = os.environ.get("DEALERBOT_SECRET_KEY_FILE") or os.path.join(ROOT, "state", "secret.key")
TID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
CID_RE = re.compile(r"^[a-z0-9_]{2,30}$")
_lock = threading.RLock()
_key_cache = [None]

def _key():
    if _key_cache[0]:
        return _key_cache[0]
    env = os.environ.get("DEALERBOT_SECRET_KEY")
    if env:
        # A 32-byte urlsafe-base64 key is used as-is; any other string (e.g. Render generateValue) is stretched with SHA-256.
        env = env.strip()
        try:
            k = base64.urlsafe_b64decode(env + "=" * (-len(env) % 4))
        except Exception:
            k = b""
        if len(k) != 32:
            import hashlib
            k = hashlib.sha256(env.encode()).digest()
    else:
        with _lock:
            if os.path.exists(KEY_FILE):
                k = base64.urlsafe_b64decode(open(KEY_FILE).read().strip() + "==")
            else:
                os.makedirs(os.path.dirname(KEY_FILE), exist_ok=True)
                k = secrets.token_bytes(32)
                fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(base64.urlsafe_b64encode(k).decode())
    _key_cache[0] = k
    return k

def reset_key_cache():
    _key_cache[0] = None

def _path(tid):
    if not TID_RE.match(tid or ""):
        raise ValueError("bad tenant id")
    return os.path.join(STATE, tid, "secrets.enc.json")

def _read(tid):
    try:
        with open(_path(tid)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

def _write(tid, doc):
    p = _path(tid)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        json.dump(doc, f)
        f.flush(); os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)

def _aad(tid, cid):
    return f"dealerbot-connect:{tid}:{cid}".encode()

def put_secret(tid, cid, fields):
    if not CID_RE.match(cid or ""):
        raise ValueError("bad connector id")
    nonce = secrets.token_bytes(12)
    ct = AESGCM(_key()).encrypt(nonce, json.dumps(fields).encode(), _aad(tid, cid))
    with _lock:
        d = _read(tid)
        d[cid] = {"v": 1, "n": base64.b64encode(nonce).decode(), "c": base64.b64encode(ct).decode(), "at": time.time()}
        _write(tid, d)

def has_secret(tid, cid):
    return cid in _read(tid)

def delete_secret(tid, cid):
    with _lock:
        d = _read(tid)
        existed = d.pop(cid, None) is not None
        if existed:
            _write(tid, d)
    return existed

def delete_all(tid):
    with _lock:
        try: os.remove(_path(tid))
        except OSError: pass

def open_secret(tid, cid):
    """Decrypts. Only connectors.credentials_for() may call this (tests enforce it)."""
    e = _read(tid).get(cid)
    if not e:
        return None
    pt = AESGCM(_key()).decrypt(base64.b64decode(e["n"]), base64.b64decode(e["c"]), _aad(tid, cid))
    return json.loads(pt.decode())
