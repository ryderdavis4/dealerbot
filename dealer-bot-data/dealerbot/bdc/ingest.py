"""Lead ingestion: signed webhook (HMAC-SHA256, JSON or ADF/XML), website form, CSV import, ADF/XML. Every path normalizes into
the same lead model, dedupes with safe merges, honors the suppression list, and writes a sync_log row with actionable errors.
Content of a lead (comments, notes) is stored as untrusted data and never treated as instructions."""
import csv, io, hmac, hashlib, json, re, secrets, time
from .. import db, config, intake, security
from ..security import Invalid
from . import model

TOLERANCE = 300   # seconds of clock skew accepted on signed webhooks
SIG_RE = re.compile(r"v1=([0-9a-f]{64})")

class HookError(Exception):
    def __init__(self, code, msg):
        self.code, self.msg = code, msg

# ---- webhook secret: generated server-side, shown once, stored encrypted (AES-256-GCM vault) ----
def rotate_secret(tid, actor, ip=None):
    from ..dbx import vault, connectors
    sec = "whsec_" + secrets.token_urlsafe(32)
    old = None
    try: old = (connectors.bdc_webhook_secret(tid) or {}).get("secret")
    except Exception: pass
    vault.put_secret(tid, "bdc_webhook", {"secret": sec, "previous": old, "rotated_at": time.time()})
    db.audit(tid, actor, "webhook.secret_rotated", "tenant", tid, {}, ip)
    return sec

def _secrets(tid):
    from ..dbx import connectors
    try:
        d = connectors.bdc_webhook_secret(tid) or {}
    except Exception:
        return []
    out = [d.get("secret")]
    if d.get("previous") and time.time() - float(d.get("rotated_at") or 0) < 24 * 3600:
        out.append(d["previous"])            # 24 h overlap after a rotation
    return [s for s in out if s]

def sign(secret, ts, body):
    return "v1=" + hmac.new(secret.encode(), str(ts).encode() + b"." + body, hashlib.sha256).hexdigest()

def verify(tid, headers, body, now=None):
    """X-DealerBot-Timestamp (unix seconds) + X-DealerBot-Signature: v1=<hex HMAC-SHA256(secret, ts + '.' + raw body)>.
    Rejects: missing/old/future timestamps, bad signatures, and replays of a signature already seen."""
    now = now or time.time()
    ts = (headers.get("X-DealerBot-Timestamp") or "").strip()
    sig = headers.get("X-DealerBot-Signature") or ""
    if not ts.isdigit():
        raise HookError(401, "missing X-DealerBot-Timestamp")
    if abs(now - int(ts)) > TOLERANCE:
        raise HookError(401, "timestamp outside the 5-minute window (check the sender's clock)")
    got = SIG_RE.findall(sig)
    if not got:
        raise HookError(401, "missing or malformed X-DealerBot-Signature (expected v1=<hex>)")
    secs = _secrets(tid)
    if not secs:
        raise HookError(401, "webhook signing is not set up for this store (rotate a webhook secret first)")
    ok = any(hmac.compare_digest(sign(s, ts, body)[3:], g) for s in secs for g in got)
    if not ok:
        raise HookError(401, "signature does not match")
    sha = hashlib.sha256((ts + "." + got[0]).encode()).hexdigest()
    db.run("DELETE FROM webhook_seen WHERE at<?", (now - 2 * TOLERANCE,))
    if db.run("INSERT OR IGNORE INTO webhook_seen(tenant_id,sig_sha,at) VALUES(?,?,?)", (tid, sha, now)).rowcount != 1:
        raise HookError(409, "replayed webhook (this signature was already used)")
    return True

def _create(tid, lead, channel, raw=None, ip=None, actor=None):
    from .. import service
    return service.create_lead(tid, lead, channel, actor, False, ip, raw)

def webhook(tid, ctype, raw, ip=None):
    if ctype in ("application/xml", "text/xml"):
        lead = intake.parse_adf(raw); system = "adf-webhook"
    else:
        try: obj = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError): raise HookError(400, "invalid JSON")
        lead = intake.parse_json_lead(obj); system = "json-webhook"
    lid, dup = _create(tid, lead, "webhook", raw, ip)
    model.log_sync(tid, "in", system, "lead", True, 1, [], {"lead_id": lid, "duplicate": dup})
    return lid, dup

FORM_FIELDS = {"first_name", "last_name", "name", "email", "phone", "comments", "message", "year", "make", "model", "trim", "stock", "vin",
               "timeframe", "trade", "sms_consent", "sms_consent_text", "company_website", "source", "preferred_contact"}

def form(tid, fields, ip=None):
    """Public website form. Honeypot field company_website must be empty (bots fill it)."""
    if fields.get("company_website"):
        model.log_sync(tid, "in", "website-form", "lead", False, 0, ["honeypot filled: treated as spam, not stored"])
        return None, False
    unknown = set(fields) - FORM_FIELDS
    if unknown:
        raise Invalid("unknown fields: " + ", ".join(sorted(unknown))[:120])
    obj = {"first_name": fields.get("first_name"), "last_name": fields.get("last_name"), "name": fields.get("name"), "email": fields.get("email"),
           "phone": fields.get("phone"), "comments": fields.get("comments") or fields.get("message"), "timeframe": fields.get("timeframe"),
           "trade": fields.get("trade"), "source": "Website form",
           "vehicle": {k: fields.get(k) for k in ("year", "make", "model", "trim", "stock", "vin") if fields.get(k)},
           "sms_consent": str(fields.get("sms_consent") or "").lower() in ("1", "true", "yes", "on"), "sms_consent_text": fields.get("sms_consent_text")}
    lead = intake.parse_json_lead(obj)
    pref = str(fields.get("preferred_contact") or "").lower()
    lid, dup = _create(tid, lead, "form", json.dumps(fields, sort_keys=True).encode(), ip)
    if pref in ("email", "phone", "text") and not dup:
        db.run("UPDATE leads SET preferences=? WHERE id=? AND tenant_id=?", (json.dumps({"channel": pref, "tag": "USER INPUT (form)"}), lid, tid))
    model.log_sync(tid, "in", "website-form", "lead", True, 1, [], {"lead_id": lid, "duplicate": dup})
    return lid, dup

ALIASES = {"first": ("first", "first name", "first_name", "firstname", "customer first name"), "last": ("last", "last name", "last_name", "lastname", "customer last name"),
           "name": ("name", "customer", "customer name", "full name"), "email": ("email", "e-mail", "email address", "customer email"),
           "phone": ("phone", "phone number", "cell", "mobile", "cell phone", "home phone"), "source": ("source", "lead source", "provider"),
           "year": ("year", "vehicle year"), "make": ("make", "vehicle make"), "model": ("model", "vehicle model"), "trim": ("trim",),
           "stock": ("stock", "stock #", "stock number", "stock_number"), "vin": ("vin",), "comments": ("comments", "notes", "message", "comment"),
           "external_id": ("lead id", "lead_id", "id", "external id", "crm id"), "timeframe": ("timeframe", "purchase timeframe")}

def csv_import(tid, raw, actor, ip=None, max_rows=5000):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Invalid("CSV must be UTF-8 text")
    rd = csv.reader(io.StringIO(text))
    try:
        hdr = [h.strip().lower() for h in next(rd)]
    except StopIteration:
        raise Invalid("CSV is empty")
    col = {}
    for k, al in ALIASES.items():
        for i, h in enumerate(hdr):
            if h in al and k not in col:
                col[k] = i
    if "email" not in col and "phone" not in col:
        raise Invalid("CSV needs an Email or Phone column (found: " + ", ".join(hdr[:12]) + ")")
    res = {"created": 0, "duplicates": 0, "suppressed": 0, "errors": [], "mapping": {k: hdr[i] for k, i in col.items()}}
    for n, row in enumerate(rd, start=2):
        if n > max_rows + 1:
            res["errors"].append(f"stopped after {max_rows} rows; split the file"); break
        if not any(c.strip() for c in row):
            continue
        g = lambda k: (row[col[k]].strip() if k in col and col[k] < len(row) else "")
        obj = {"first_name": g("first"), "last_name": g("last"), "name": g("name"), "email": g("email"), "phone": g("phone"),
               "source": g("source") or "CSV import", "comments": g("comments"), "timeframe": g("timeframe"), "external_id": g("external_id"),
               "vehicle": {k: g(k) for k in ("year", "make", "model", "trim", "stock", "vin") if g(k)}}
        try:
            lead = intake.parse_json_lead(obj)
        except Invalid as e:
            res["errors"].append(f"row {n}: " + "; ".join(e.details) + " (fix the row and re-upload; rows already imported are de-duplicated)")
            continue
        lid, dup = _create(tid, lead, "csv", None, ip, actor)
        if dup: res["duplicates"] += 1
        else:
            res["created"] += 1
            if db.one("SELECT 1 FROM leads WHERE id=? AND lifecycle='do_not_contact'", (lid,)): res["suppressed"] += 1
    model.log_sync(tid, "in", "csv", "lead", not res["errors"], res["created"], res["errors"][:50],
                   {"duplicates": res["duplicates"], "mapping": res["mapping"]})
    db.audit(tid, actor, "leads.csv_import", "tenant", tid, {k: res[k] for k in ("created", "duplicates", "suppressed")} | {"errors": len(res["errors"])}, ip)
    return res
