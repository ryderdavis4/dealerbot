"""Small file-backed state store for pricing (settings, costs, actions, audit, value log, events).
State lives in DEALERBOT_PRICING_STATE (default <data root>/pricing_state).

Scopes: private tenants (unguessable t_ ids, created through the API) write to scope "main".
Public seeded demo tenants (readable slugs) write to a per-browser sandbox scope "s-<sid>" so a
visitor's cost inputs / actions never leak into anyone else's numbers."""
import os, json, re, time, threading, tempfile, datetime

DATA_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_ROOT = os.environ.get("DEALERBOT_PRICING_STATE") or os.path.join(DATA_ROOT, "pricing_state")
TID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
SID_RE = re.compile(r"^[a-f0-9]{12,32}$")
MAX_SESSIONS_PER_TENANT = 400
_lock = threading.RLock()

def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")

def atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, indent=1, default=str)
        f.flush(); os.fsync(f.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)

def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def append_jsonl(path, obj):
    with _lock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps(obj, default=str) + "\n")
            f.flush(); os.fsync(f.fileno())

def read_jsonl(path, limit=None):
    out = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out[-limit:] if limit else out

class Scope:
    """Per-tenant + per-scope file paths."""
    def __init__(self, tid, sid=None, public=False):
        if not TID_RE.match(tid or ""):
            raise ValueError("bad tenant id")
        self.tid = tid
        self.tenant_dir = os.path.join(STATE_ROOT, tid)
        if public:
            if not sid or not SID_RE.match(sid):
                raise ValueError("session id required for public demo tenants")
            self.name = "s-" + sid
        else:
            self.name = "main"
        self.public = public
        self.dir = os.path.join(self.tenant_dir, "scopes", self.name)
    def p(self, name):
        return os.path.join(self.dir, name)
    def ensure(self):
        if self.public and not os.path.isdir(self.dir):
            base = os.path.join(self.tenant_dir, "scopes")
            os.makedirs(base, exist_ok=True)
            if len(os.listdir(base)) >= MAX_SESSIONS_PER_TENANT:
                raise PermissionError("too many demo sandboxes; try again later")
        os.makedirs(self.dir, exist_ok=True)
        return self
    def shared(self, name):
        return os.path.join(self.tenant_dir, name)

def lock():
    return _lock
