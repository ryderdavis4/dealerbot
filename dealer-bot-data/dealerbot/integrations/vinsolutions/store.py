"""Per-tenant file store for CRM integration data. Everything lives under <VIN_DATA>/<tenant>/vin/ .
Default VIN_DATA is the shared tenants dir (additive subfolder 'vin'); tests/8096 use DEALERBOT_VIN_DATA to stay isolated."""
import os, json, re, time, threading, tempfile, secrets, hashlib, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
_lock = threading.RLock()
MAX_LEADS = 5000


def data_root():
    return os.environ.get("DEALERBOT_VIN_DATA") or os.path.join(ROOT, "tenants")


def now_iso():
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def tdir(tid, sub=None):
    if not TID_RE.match(tid or ""):
        raise ValueError("bad tenant id")
    d = os.path.join(data_root(), tid, "vin")            # directories are created lazily on first write (reads never touch disk state)
    return os.path.join(d, sub) if sub else d


def _read(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, indent=1, default=str)
    os.chmod(tmp, 0o644); os.replace(tmp, path)


DEFAULT_CFG = {
    "inbound_token": None,                 # secret per-tenant token used in the inbound address / URL
    "crm": "vinsolutions",
    "crm_adf_address": "",                 # the dealer's VinSolutions ADF/XML intake address (dealer provides)
    "crm_bcc_address": "",                 # dealer's CRM email-logging address, only if VinSolutions confirms one exists for their account
    "manager_email": "",                   # digest recipient (draft only)
    "outbound_mode": "off",                # off | csv | bcc_dry_run | api   (api needs credentials and stays blocked until then)
    "api": {"base_url": "", "token_url": "", "client_id": "", "api_key_set": False, "dealer_id": "", "service_user_id": ""},  # secrets are NEVER stored here
    "missed_after_minutes": 30,
    "influence_days": 14,
    "steps": {},                           # wizard checklist ticks (dealer-confirmed, self-reported)
}


def load_cfg(tid):
    c = json.loads(json.dumps(DEFAULT_CFG))
    c.update(_read(os.path.join(tdir(tid), "config.json"), {}))
    return c


def save_cfg(tid, cfg):
    with _lock:
        _write(os.path.join(tdir(tid), "config.json"), cfg)


def ensure_token(tid):
    with _lock:
        c = load_cfg(tid)
        if not c.get("inbound_token"):
            c["inbound_token"] = "k" + secrets.token_hex(10)
            save_cfg(tid, c)
        return c["inbound_token"]


def find_tenant_by_token(token):
    if not re.match(r"^k[0-9a-f]{20}$", token or ""):
        return None
    base = data_root()
    if not os.path.isdir(base):
        return None
    for tid in os.listdir(base):
        p = os.path.join(base, tid, "vin", "config.json")
        if os.path.isfile(p) and _read(p, {}).get("inbound_token") == token:
            return tid
    return None


# ------------------------------------------------------------------ leads
def leads(tid):
    return _read(os.path.join(tdir(tid), "leads.json"), [])


def _fp(l):
    v = l.get("vehicle") or {}
    key = "|".join([(l.get("email") or l.get("phone10") or (l.get("first", "") + l.get("last", ""))).lower(), v.get("stock") or v.get("vin") or v.get("model", ""), (l.get("request_date") or "")[:16]])
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def add_lead(tid, lead, message_id=None, is_test=False, received_at=None):
    """Insert a normalized lead. Returns (lead_record, created:bool). De-duplicates on message-id and lead fingerprint
    (resends: ADF status="resend" is stored as an update on the existing lead, never a second lead)."""
    with _lock:
        ls = leads(tid)
        fp = _fp(lead)
        for x in ls:
            if (message_id and x.get("message_id") == message_id) or x.get("fp") == fp:
                x["duplicates"] = x.get("duplicates", 0) + 1
                _write(os.path.join(tdir(tid), "leads.json"), ls)
                return x, False
        rec = dict(lead)
        rec.update(id="C" + secrets.token_hex(5), fp=fp, message_id=message_id, test=bool(is_test), received_at=received_at or now_iso(),
                   status="new", duplicates=0)
        ls.insert(0, rec)
        _write(os.path.join(tdir(tid), "leads.json"), ls[:MAX_LEADS])
        return rec, True


def update_lead(tid, lid, **kw):
    with _lock:
        ls = leads(tid)
        for x in ls:
            if x["id"] == lid:
                x.update(kw); _write(os.path.join(tdir(tid), "leads.json"), ls); return x
    return None


# ------------------------------------------------------------------ activity log (what Dealer Bot did / what the CRM says happened)
def activity(tid):
    return _read(os.path.join(tdir(tid), "activity.json"), [])


# delivery: "sent" (left our system to the customer, or the dealer confirms it went out) | "approved" (approved, not yet sent) | "imported" (from a CRM export) | "dry_run"
ACT_KINDS = {"reply_sent", "followup_sent", "price_match_alert_sent", "price_match_approved", "appointment_set", "appointment_showed", "note", "first_response_import"}
DELIVERY = {"sent", "approved", "imported", "dry_run"}


def add_activity(tid, ev):
    if ev.get("kind") not in ACT_KINDS:
        raise ValueError("unknown activity kind")
    if ev.get("delivery", "sent") not in DELIVERY:
        raise ValueError("unknown delivery state")
    with _lock:
        a = activity(tid)
        ev = dict(ev); ev.setdefault("at", now_iso()); ev.setdefault("id", "A" + secrets.token_hex(5)); ev.setdefault("source", "dealerbot")
        a.append(ev)
        _write(os.path.join(tdir(tid), "activity.json"), a[-20000:])
        return ev


# ------------------------------------------------------------------ outcomes (sold / lost / appointment) - only ever from imports or a CRM adapter
def outcomes(tid):
    return _read(os.path.join(tdir(tid), "outcomes.json"), {"rows": [], "imports": []})


def save_outcomes(tid, obj):
    with _lock:
        _write(os.path.join(tdir(tid), "outcomes.json"), obj)


def outbox(tid):
    return _read(os.path.join(tdir(tid), "outbox.json"), [])


def save_outbox(tid, items):
    with _lock:
        _write(os.path.join(tdir(tid), "outbox.json"), items[-5000:])
