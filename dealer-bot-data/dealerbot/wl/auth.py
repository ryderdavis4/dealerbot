"""Server-side tenant resolution. The tenant a request may act on is decided ONLY by the credential it carries:
  - X-DB-Store-Token (or Authorization: Bearer) -> the single tenant that token was issued for (global index AND the
    tenant's own record must agree), role 'admin';
  - X-DB-Review -> valid only for a tenant configured with auth.mode 'engine_review_key' whose own config holds the key's
    SHA-256 (Stevens Creek pilot), role 'admin';
  - no credential -> the public DEMO tenant only (role 'demo'), or a public tenant's brand only.
A URL tenant id that does not match the credential's tenant gets 404 (existence is not revealed)."""
import os, json, hmac, hashlib
from . import store

class Ctx:
    def __init__(self, tid, role, actor, auth):
        self.tid, self.role, self.actor, self.auth = tid, role, actor, auth
    @property
    def admin(self): return self.role == "admin"

class AErr(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

def _token(h):
    t = (h.headers.get("X-DB-Store-Token") or "").strip()
    if not t:
        a = (h.headers.get("Authorization") or "").strip()
        if a.lower().startswith("bearer "): t = a[7:].strip()
    return t or None

def _review_ok(h, tid):
    key = (h.headers.get("X-DB-Review") or "").strip()
    if not key or len(key) > 200: return False
    t = store.tenant(tid) or {}
    if (t.get("auth") or {}).get("mode") != "engine_review_key": return False
    from .. import engine
    try:
        with open(os.path.join(engine.TENANTS, tid, "config.json")) as f:
            want = json.load(f).get("review_key_sha256")
    except (OSError, ValueError):
        return False
    return bool(want) and hmac.compare_digest(hashlib.sha256(key.encode()).hexdigest(), want)

def auth_kind(h, tid):
    """For the usage log only (never trusted for access)."""
    if _token(h): return "token"
    if h.headers.get("X-DB-Review"): return "review_key"
    return "none"

def resolve(h, tid, need="read"):
    """need: 'brand' (public page branding), 'read' / 'write' (store data). Returns Ctx or raises AErr(404/403)."""
    t = store.tenant(tid) if store.valid_tid(tid or "") else None
    if not t:
        raise AErr(404, "store not found")
    tok = _token(h)
    if tok:
        bound = store.token_tenant(tok)
        if not bound:
            raise AErr(403, "invalid or revoked store token")
        if bound[0] != tid:
            raise AErr(404, "store not found")          # cross-tenant: do not reveal that the other store exists
        return Ctx(tid, "admin", f"{bound[1]} (store token)", "token")
    if h.headers.get("X-DB-Review"):
        if _review_ok(h, tid):
            return Ctx(tid, "admin", "Ryder Davis (private review key)", "review_key")
        raise AErr(404, "store not found")
    if t.get("demo") and t.get("visibility") == "public":
        return Ctx(tid, "demo", "demo visitor", "none")
    if need == "brand" and t.get("visibility") == "public":
        return Ctx(tid, "public", "visitor", "none")
    if t.get("visibility") == "public":
        raise AErr(403, "sign in with this store's token")
    raise AErr(404, "store not found")
