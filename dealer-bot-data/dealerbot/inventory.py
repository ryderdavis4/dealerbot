"""Read a tenant's synced inventory (real public data, with capture time) and look vehicles up."""
import os, json, threading
from . import engine, config

_cache = {}
_lock = threading.Lock()

def _load(path):
    try:
        m = os.stat(path).st_mtime
    except OSError:
        return None
    with _lock:
        c = _cache.get(path)
        if c and c[0] == m:
            return c[1]
    doc = engine.read_json(path)
    if doc is None:
        return None
    with _lock:
        _cache[path] = (m, doc)
        if len(_cache) > 64:
            _cache.pop(next(iter(_cache)))
    return doc

def store_doc(tenant_id):
    return _load(os.path.join(engine.tenant_dir(tenant_id), "inventory.json"))

def matches_doc(tenant_id):
    return _load(os.path.join(engine.tenant_dir(tenant_id), "matches.json"))

def competitor_doc(tenant_id, cid):
    return _load(os.path.join(engine.tenant_dir(tenant_id), "competitors", cid + ".json"))

def public_unit(u):
    keep = ("vin", "stock_number", "condition", "certified", "year", "make", "model", "trim", "name", "body", "exterior_color", "mileage", "msrp",
            "dealer_price", "advertised_price_with_fees", "advertised_headline_price", "advertised_headline_label", "conditional_total",
            "call_for_price", "status", "in_transit", "days_on_lot", "inventory_date", "detail_url", "photo_url", "captured_at", "last_changed_at", "first_seen_at")
    return {k: u.get(k) for k in keep}

def price_of(u):
    return u.get("advertised_price_with_fees") or u.get("advertised_headline_price")

def _n(s):
    return (str(s or "")).strip().lower()

def find_unit(tenant_id, vehicle):
    """Best matching unit for a lead's vehicle of interest, or None. Returns (unit, how)."""
    doc = store_doc(tenant_id)
    if not doc:
        return None, None
    units = doc.get("units", [])
    vin, stock = _n(vehicle.get("vin")), _n(vehicle.get("stock"))
    if vin:
        for u in units:
            if _n(u.get("vin")) == vin:
                return u, "vin"
    if stock:
        for u in units:
            if _n(u.get("stock_number")) == stock:
                return u, "stock"
    model, year, trim, make = _n(vehicle.get("model")), _n(vehicle.get("year")), _n(vehicle.get("trim")), _n(vehicle.get("make"))
    if model:
        cands = [u for u in units if _n(u.get("model")) == model and (not make or _n(u.get("make")) == make)]
        if year:
            c2 = [u for u in cands if str(u.get("year")) == year]
            cands = c2 or cands
        if trim:
            c3 = [u for u in cands if _n(u.get("trim")) == trim]
            cands = c3 or cands
        cands = [u for u in cands if u.get("status", "In Stock") and not u.get("call_for_price")] or cands
        cands.sort(key=lambda u: (price_of(u) is None, price_of(u) or 0))
        if cands:
            return cands[0], "model"
    return None, None

def alternatives(tenant_id, vehicle, exclude_vin=None, n=2):
    doc = store_doc(tenant_id)
    if not doc or not vehicle.get("model"):
        return []
    out = [u for u in doc.get("units", []) if _n(u.get("model")) == _n(vehicle.get("model")) and u.get("vin") != exclude_vin
           and price_of(u) and _n(u.get("status")) in ("in stock", "")]
    out.sort(key=lambda u: price_of(u))
    return out[:n]

def search(tenant_id, condition=None, q=None, limit=50, offset=0):
    doc = store_doc(tenant_id)
    if not doc:
        return None
    units = doc.get("units", [])
    if condition in ("new", "used"):
        units = [u for u in units if u.get("condition") == condition]
    if q:
        ql = _n(q)
        units = [u for u in units if ql in (" ".join(str(u.get(k) or "") for k in ("name", "stock_number", "vin", "exterior_color", "trim"))).lower()]
    total = len(units)
    return {"store": doc.get("store"), "captured_at": doc.get("captured_at"), "stale": doc.get("stale"), "status": doc.get("status"),
            "counts": doc.get("counts"), "total": total, "units": [public_unit(u) for u in units[offset:offset + limit]]}
