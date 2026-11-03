"""Per-tenant usage / access log: page views and API calls, written to the tenant's own usage.jsonl.
Never records query strings, keys, tokens or full IPs (IP is hashed). On the free Render plan the data dir is wiped when the
instance restarts, so this log resets then."""
import re, hashlib, urllib.parse
from . import store

PATTERNS = [
    (re.compile(r"^/s/([a-z0-9][a-z0-9-]{2,47})/?$"), "page"),
    (re.compile(r"^/api/wl/t/([a-z0-9][a-z0-9-]{2,47})(/.*)?$"), "api"),
    (re.compile(r"^/api/(?:pricing|engine|dbx)/([a-z0-9][a-z0-9_-]{2,63})(/.*)?$"), "api"),
]

def tenant_of(raw_path, host=None):
    u = urllib.parse.urlsplit(raw_path or "")
    for rx, kind in PATTERNS:
        m = rx.match(u.path)
        if m: return m.group(1), kind
    if u.path in ("/", "/index.html"):
        s = (urllib.parse.parse_qs(u.query).get("store") or [None])[0]
        if s: return s, "page"
        t = store.tenant_for_host(host)
        if t: return t, "page"
    return None, None

def record(raw_path, method, code, host, ip, auth):
    tid, kind = tenant_of(raw_path, host)
    if not tid or not store.exists(tid):
        return
    store.append(tid, "usage.jsonl", {"at": store.now_iso(), "kind": kind, "method": method, "path": urllib.parse.urlsplit(raw_path).path[:200],
                                      "status": int(code) if str(code).isdigit() else str(code), "auth": auth,
                                      "ip_hash": hashlib.sha256((ip or "").encode()).hexdigest()[:10]})

def summary(tid, n=5000):
    rows = store.tail(tid, "usage.jsonl", n)
    pv = sum(1 for r in rows if r["kind"] == "page"); api = sum(1 for r in rows if r["kind"] == "api")
    return {"page_views": pv, "api_calls": api, "first_at": rows[0]["at"] if rows else None, "last_at": rows[-1]["at"] if rows else None,
            "recent": list(reversed(rows[-50:])), "label": "MEASURED",
            "source": "Dealer Bot server access log for this store (page views + API calls)",
            "note": "Free Render plan: the data dir is wiped on restart / spin-down, so this log resets then."}
