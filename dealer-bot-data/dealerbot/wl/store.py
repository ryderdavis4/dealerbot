"""Tenant registry + per-tenant file storage. Every path is derived from a validated tenant id; nothing outside the
tenant's own directory is ever read or written for that tenant. Adding a dealer = writing a new tenant directory (sign-up flow);
no code change or rebuild."""
import os, re, json, time, threading, tempfile, hashlib, secrets, datetime

TID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,47}$")
RESERVED = {"assets", "api", "admin", "signup", "static", "www", "app", "gm", "db", "wl", "new", "billing", "login"}
_locks = {}
_glock = threading.RLock()

def root():
    d = os.environ.get("DEALERBOT_WL_DIR") or os.path.join(os.environ.get("DEALERBOT_DATA_DIR") or
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data"), "wl")
    return d

def tenants_root():
    return os.path.join(root(), "tenants")

def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")

def valid_tid(tid):
    return isinstance(tid, str) and bool(TID_RE.match(tid)) and tid not in RESERVED

def tdir(tid):
    if not valid_tid(tid):
        raise KeyError("bad tenant id")
    p = os.path.realpath(os.path.join(tenants_root(), tid))
    if os.path.dirname(p) != os.path.realpath(tenants_root()):
        raise KeyError("bad tenant id")
    return p

def tpath(tid, name):
    if not re.match(r"^[a-z_]{1,40}\.(json|jsonl|bin)$", name):
        raise ValueError("bad file name")
    return os.path.join(tdir(tid), name)

def lock(tid):
    with _glock:
        return _locks.setdefault(tid, threading.RLock())

def exists(tid):
    try:
        return os.path.isfile(os.path.join(tdir(tid), "tenant.json"))
    except KeyError:
        return False

def read(tid, name, default=None):
    try:
        with open(tpath(tid, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def write(tid, name, obj, mode=0o600):
    p = tpath(tid, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, indent=1, default=str)
        f.flush(); os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, p)

def append(tid, name, rec, max_bytes=4_000_000):
    p = tpath(tid, name)
    with lock(tid):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        try:
            if os.path.getsize(p) > max_bytes:
                os.replace(p, p + ".1")
        except OSError:
            pass
        with open(p, "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")

def tail(tid, name, n=200):
    try:
        with open(tpath(tid, name)) as f:
            lines = f.readlines()[-n:]
    except OSError:
        return []
    out = []
    for l in lines:
        try: out.append(json.loads(l))
        except ValueError: pass
    return out

def tenant(tid):
    return read(tid, "tenant.json") if exists(tid) else None

def list_tids():
    try:
        return sorted(t for t in os.listdir(tenants_root()) if valid_tid(t) and exists(t))
    except OSError:
        return []

# ---------- store tokens (the credential that binds a request to ONE tenant) ----------
def _h(s):
    return hashlib.sha256(s.encode()).hexdigest()

def tokens_path():
    return os.path.join(root(), "tokens.json")

def issue_token(tid, label, ttl=None):
    """New store token (session). Only its SHA-256 is stored (global index + the tenant's own record)."""
    tok = "dbs_" + secrets.token_urlsafe(32)
    with _glock:
        idx = _read_json(tokens_path(), {})
        now = time.time()
        idx = {k: v for k, v in idx.items() if not v.get("exp") or v["exp"] > now}
        idx[_h(tok)] = {"tid": tid, "label": label[:80], "created_at": now_iso(), "exp": (now + ttl) if ttl else None}
        _write_json(tokens_path(), idx)
    with lock(tid):
        t = tenant(tid) or {}
        a = t.setdefault("auth", {}); a["token_sha256"] = (a.get("token_sha256") or [])[-49:] + [_h(tok)]
        write(tid, "tenant.json", t)
    return tok

def token_tenant(tok):
    """Tenant bound to a store token, or None. Both the global index AND the tenant's own record must agree."""
    if not isinstance(tok, str) or not tok.startswith("dbs_") or len(tok) > 200:
        return None
    h = _h(tok)
    e = _read_json(tokens_path(), {}).get(h)
    if not e or (e.get("exp") and e["exp"] < time.time()):
        return None
    t = tenant(e["tid"])
    if not t or h not in ((t.get("auth") or {}).get("token_sha256") or []):
        return None
    return e["tid"], e.get("label") or "store admin"

def _read_json(p, d):
    try:
        with open(p) as f: return json.load(f)
    except (OSError, ValueError): return d

def _write_json(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)

# ---------- host-header mapping (custom domains / subdomains) ----------
_hostcache = {"at": 0, "map": {}}

def host_map():
    if time.time() - _hostcache["at"] < 10:
        return _hostcache["map"]
    m = {}
    base = (os.environ.get("DEALERBOT_DOMAIN") or "").strip().lower()
    for tid in list_tids():
        b = (tenant(tid) or {}).get("brand") or {}
        for d in b.get("domains") or []:
            m[d.lower()] = tid
        sub = b.get("subdomain")
        if base and sub:
            m[f"{sub}.{base}".lower()] = tid
    _hostcache.update(at=time.time(), map=m)
    return m

def tenant_for_host(host):
    host = (host or "").split(":")[0].strip().lower().rstrip(".")
    return host_map().get(host) if host else None

def invalidate_hosts():
    _hostcache["at"] = 0

# ---------- create ----------
def new_tid(name):
    base = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:36] or "store"
    if len(base) < 3: base = (base + "-store")[:36]
    tid = base
    while not valid_tid(tid) or exists(tid):
        tid = f"{base}-{secrets.token_hex(2)}"
    return tid

def create(tenant_doc):
    tid = tenant_doc["id"]
    with lock(tid):
        if exists(tid):
            raise FileExistsError(tid)
        os.makedirs(tdir(tid), mode=0o700, exist_ok=True)
        write(tid, "tenant.json", tenant_doc)
    invalidate_hosts()
    return tid

def seed(seed_dir):
    """Copy bundled tenant definitions (seed/wl/<tid>/tenant.json) into the data dir if missing. Never overwrites."""
    added = []
    try:
        names = sorted(os.listdir(seed_dir))
    except OSError:
        return added
    for tid in names:
        src = os.path.join(seed_dir, tid, "tenant.json")
        if valid_tid(tid) and os.path.isfile(src) and not exists(tid):
            with open(src) as f:
                doc = json.load(f)
            doc["id"] = tid
            create(doc)
            added.append(tid)
    return added

# ---------- users (sign-in with email + password; a user belongs to exactly ONE tenant) ----------
SESSION_TTL = 14 * 24 * 3600

def users_path():
    return os.path.join(root(), "users.json")

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$" + salt.hex() + "$" + h.hex()

def check_pw(pw, stored):
    try:
        _, s, h = stored.split("$")
        import hmac as _hm
        return _hm.compare_digest(hash_pw(pw, bytes.fromhex(s)).split("$")[2], h)
    except Exception:
        return False

def add_user(tid, email, name, role, pw):
    email = email.strip().lower()
    with _glock:
        idx = _read_json(users_path(), {})
        if email in idx:
            raise FileExistsError("email already registered")
        idx[email] = tid
        _write_json(users_path(), idx)
    with lock(tid):
        t = tenant(tid)
        t.setdefault("users", []).append({"email": email, "name": name, "role": role, "pw": hash_pw(pw), "created_at": now_iso()})
        write(tid, "tenant.json", t)

def login(email, pw):
    email = (email or "").strip().lower()
    tid = _read_json(users_path(), {}).get(email)
    t = tenant(tid) if tid else None
    u = next((u for u in (t or {}).get("users", []) if u["email"] == email), None)
    if not u or not check_pw(pw or "", u["pw"]):
        hash_pw("x" * 10)          # constant-ish time
        return None
    return tid, issue_token(tid, f"{u['name']} ({u['role']})", ttl=SESSION_TTL)

def revoke_token(tok):
    h = _h(tok or "")
    with _glock:
        idx = _read_json(tokens_path(), {}); e = idx.pop(h, None); _write_json(tokens_path(), idx)
    if e:
        with lock(e["tid"]):
            t = tenant(e["tid"])
            if t:
                a = t.setdefault("auth", {}); a["token_sha256"] = [x for x in a.get("token_sha256") or [] if x != h]; write(e["tid"], "tenant.json", t)
