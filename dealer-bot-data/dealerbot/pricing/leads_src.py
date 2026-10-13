"""READ-ONLY view of a tenant's real leads from the platform database (if the platform is installed and the tenant has leads).
Opens SQLite with mode=ro; never writes; never sends. Returns [] when unavailable so callers show an honest empty state."""
import os, json, sqlite3

def _db_path():
    p = os.environ.get("DEALERBOT_DB")
    if p:
        return p
    base = os.environ.get("DEALERBOT_DATA_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "data", "dealerbot.db")

def _conn():
    p = _db_path()
    if not os.path.exists(p):
        return None
    try:
        c = sqlite3.connect("file:" + p + "?mode=ro", uri=True, timeout=3)
        c.row_factory = sqlite3.Row
        return c
    except sqlite3.Error:
        return None

def available(tid):
    c = _conn()
    if not c:
        return False
    try:
        return c.execute("SELECT 1 FROM tenants WHERE id=?", (tid,)).fetchone() is not None
    except sqlite3.Error:
        return False
    finally:
        c.close()

def leads_for(tid, include_tests=False, limit=2000):
    c = _conn()
    if not c:
        return []
    try:
        q = "SELECT id,created_at,source,first,last,email,phone,vehicle,status,stopped,is_test,sms_consent FROM leads WHERE tenant_id=?"
        if not include_tests:
            q += " AND is_test=0"
        rows = c.execute(q + " ORDER BY created_at DESC LIMIT ?", (tid, limit)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        c.close()
    out = []
    for r in rows:
        try:
            veh = json.loads(r["vehicle"] or "{}")
        except ValueError:
            veh = {}
        out.append({"id": r["id"], "created_at": r["created_at"], "source": r["source"], "first": r["first"], "last": r["last"], "email": r["email"],
                    "vehicle": veh, "status": r["status"], "stopped": r["stopped"], "is_test": bool(r["is_test"]), "origin": "platform"})
    return out

def norm(s):
    return (str(s or "")).strip().lower()

def leads_on_unit(leads, row):
    """Split leads into (open_on_unit, past_same_model). Matches by VIN/stock first, then year/make/model/trim."""
    open_, past = [], []
    for l in leads:
        if l.get("stopped") or l["status"] in ("sold", "staff", "stopped"):
            continue
        v = l["vehicle"] or {}
        vin, stock = norm(v.get("vin")), norm(v.get("stock"))
        on_unit = (vin and vin == norm(row["vin"])) or (stock and stock == norm(row.get("stock")))
        same_model = norm(v.get("model")) == norm(row["model"]) and (not v.get("year") or str(v["year"]) == str(row["year"])) and (not v.get("trim") or norm(v["trim"]) == norm(row["trim"]))
        if on_unit:
            open_.append(l)
        elif same_model and not (vin or stock):
            open_.append(l)
        elif same_model:
            past.append(l)
    return open_, past

def sold_events(tid):
    """Leads the platform recorded as sold (real recorded data), with vehicle info and time."""
    c = _conn()
    if not c:
        return []
    try:
        rows = c.execute("SELECT l.id, l.vehicle, l.status, a.at FROM leads l JOIN audit a ON a.entity='lead' AND a.entity_id=l.id "
                         "WHERE l.tenant_id=? AND l.status='sold' AND l.is_test=0 AND a.action LIKE 'lead.status%' ORDER BY a.at", (tid,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        c.close()
    out = []
    for r in rows:
        try:
            out.append({"lead_id": r["id"], "vehicle": json.loads(r["vehicle"] or "{}"), "at": r["at"]})
        except ValueError:
            pass
    return out
