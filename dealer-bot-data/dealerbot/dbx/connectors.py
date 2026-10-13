"""Connector registry + per-tenant connector state. Honest statuses only:
  connected                 - data is really flowing (a lead feed delivered real leads, or a CSV export was imported)
  needs_credentials         - nothing saved yet
  awaiting_vendor_approval  - credentials saved (encrypted) but Dealer Bot has no vendor-approved API access; NO calls are made to the vendor
Dealer Bot is not a partner of, certified by, or endorsed by any of these vendors. Nothing here sends anything to a customer."""
import os, json, re, time, datetime
from . import vault
from ..pricing.store import read_json, atomic_write, now_iso, lock

CRM = {
    "vinsolutions": {"name": "VinSolutions", "auth": "api_key", "fields": [("api_key", "API key", True), ("dealer_id", "Dealer ID", False)],
        "vendor_note": "VinSolutions API access requires the vendor's Partner Program enablement. Dealer Bot is not a VinSolutions partner yet, so no API calls are made. Lead feed (ADF/XML) and Sold Log CSV work today.",
        "unlocks": ["Activity notes back to the CRM", "Live lead status", "Sold-deal outcomes without CSV"]},
    "dealersocket": {"name": "DealerSocket", "auth": "api_key", "fields": [("api_key", "API key", True), ("dealer_id", "Dealership ID", False)],
        "vendor_note": "DealerSocket API access is granted by the vendor per integration. Dealer Bot has no approved access yet, so no API calls are made. Lead feed (ADF/XML) and CSV export work today.",
        "unlocks": ["Lead and activity write-back", "Appointment status", "Sold-deal outcomes without CSV"]},
    "eleads": {"name": "eLeads", "auth": "api_key", "fields": [("api_key", "API key", True), ("dealer_id", "Dealer code", False)],
        "vendor_note": "eLeads integrations are provisioned by the vendor. Dealer Bot has no approved access yet, so no API calls are made. Lead feed (ADF/XML) and CSV export work today.",
        "unlocks": ["Lead write-back", "Appointment status", "Sold-deal outcomes without CSV"]},
    "tekion": {"name": "Tekion", "auth": "oauth", "fields": [("client_id", "Client ID", False), ("client_secret", "Client secret", True), ("dealer_id", "Dealer ID", False)],
        "vendor_note": "Tekion's API uses OAuth client credentials issued through the vendor's partner program. Dealer Bot has no approved access yet, so no API calls are made. Lead feed and CSV export work today.",
        "unlocks": ["Deals and service history", "Lead write-back", "Sold-deal outcomes without CSV"]},
    "drivecentric": {"name": "DriveCentric", "auth": "api_key", "fields": [("api_key", "API key", True), ("dealer_id", "Store ID", False)],
        "vendor_note": "DriveCentric API access is issued by the vendor. Dealer Bot has no approved access yet, so no API calls are made. Lead feed and CSV export work today.",
        "unlocks": ["Lead write-back", "Appointment status", "Sold-deal outcomes without CSV"]},
    "generic": {"name": "Other CRM / CSV / email", "auth": "none", "fields": [],
        "vendor_note": "No vendor login needed: leads arrive by webhook (ADF/XML or JSON) or forwarded lead email, and sales by CSV export.",
        "unlocks": ["Lead replies drafted in minutes", "Response-time measurement", "Sold-deal outcomes from CSV"]},
}
ORDER = ["vinsolutions", "dealersocket", "eleads", "tekion", "drivecentric", "generic"]
LOGIN_FIELDS = [("username", "Login username", False), ("password", "Login password", True)]
MAX_FIELD = 400
SAFE = re.compile(r"^[\x20-\x7e]{1,%d}$" % MAX_FIELD)

class CErr(Exception):
    def __init__(self, code, msg, details=None): self.code, self.msg, self.details = code, msg, details

def _dir(tid):
    if not vault.TID_RE.match(tid or ""): raise CErr(404, "tenant not found")
    return os.path.join(vault.STATE, tid)

def _state(tid): return read_json(os.path.join(_dir(tid), "connectors.json"), {}) or {}
def _save(tid, st): atomic_write(os.path.join(_dir(tid), "connectors.json"), st)

def credentials_for(tid, cid):
    """The ONLY entry point that decrypts a credential: used by the connector that needs it (none call a vendor yet)."""
    if cid not in CRM: raise CErr(404, "unknown connector")
    return vault.open_secret(tid, cid)

def crm_webhook_secret(tid):
    """Decrypts the dealer's own CRM webhook auth header value (used only by dealerbot.crm when pushing approved ADF)."""
    return vault.open_secret(tid, "crm_webhook") if vault.has_secret(tid, "crm_webhook") else None

def bdc_webhook_secret(tid):
    """Decrypts the store's inbound lead-webhook signing secret (used only by dealerbot.bdc.ingest to verify HMAC signatures)."""
    return vault.open_secret(tid, "bdc_webhook") if vault.has_secret(tid, "bdc_webhook") else None

OPERATOR_PLATFORMS = ("vinsolutions", "tekion", "vauto", "website_admin")

def operator_credentials(tid, platform, who, action):
    """Decrypts a 'sign in as the dealer' login for the operator ONLY (dealerbot.opmode.core). Every use is audit-logged (who, platform, action, when)."""
    if platform not in OPERATOR_PLATFORMS: raise CErr(404, "unknown platform")
    from ..opmode import core as OP
    OP.audit(tid, who, platform, "credential.use:" + str(action)[:40], "decrypted for this action")
    return vault.open_secret(tid, "op_" + platform)

def operator_session(tid, platform):
    """Decrypts the operator's stored browser session (cookies) for one platform. Same encryption as credentials."""
    if platform not in OPERATOR_PLATFORMS: raise CErr(404, "unknown platform")
    return vault.open_secret(tid, "op_" + platform + "_session") if vault.has_secret(tid, "op_" + platform + "_session") else None

def _field_spec(cid, login_only):
    c = CRM[cid]
    return LOGIN_FIELDS if login_only else c["fields"]

def save_connector(ctx, cid, body, audit):
    if cid not in CRM: raise CErr(404, "unknown connector")
    if cid == "generic": raise CErr(400, "This connector has no credentials. Use the intake address and CSV upload.")
    login_only = bool(body.get("login_only"))
    spec = _field_spec(cid, login_only)
    errs, secret_vals, plain = [], {}, {}
    for key, label, is_secret in spec:
        v = body.get(key)
        if v is None or str(v).strip() == "":
            if is_secret or key in ("username",): errs.append(f"{label} is required")
            continue
        v = str(v).strip()
        if not SAFE.match(v): errs.append(f"{label}: printable characters only, up to {MAX_FIELD}"); continue
        (secret_vals if is_secret else plain)[key] = v
    if login_only and body.get("consent") is not True:
        errs.append("Consent is required to store a login (see the warning)")
    extra = set(body) - {k for k, _, _ in spec} - {"login_only", "consent"}
    if extra: errs.append("unknown fields: " + ", ".join(sorted(extra))[:80])
    if errs: raise CErr(400, "validation failed", errs)
    with lock():
        vault.put_secret(ctx.tid, cid, {**plain, **secret_vals})
        st = _state(ctx.tid)
        st[cid] = {"saved_at": now_iso(), "saved_by": ctx.actor, "login_only": login_only, "public": plain,
                   "consent": {"at": now_iso(), "by": ctx.actor} if login_only else None}
        _save(ctx.tid, st)
    audit("connect.credentials_saved", cid, {"login_only": login_only, "fields": sorted(list(plain) + list(secret_vals))})
    return public_connector(ctx, cid)

def revoke_connector(ctx, cid, audit):
    if cid not in CRM: raise CErr(404, "unknown connector")
    with lock():
        existed = vault.delete_secret(ctx.tid, cid)
        st = _state(ctx.tid); st.pop(cid, None); _save(ctx.tid, st)
    audit("connect.credentials_revoked", cid, {"had_secret": existed})
    return public_connector(ctx, cid)

def set_primary(ctx, cid, audit):
    if cid not in CRM: raise CErr(404, "unknown connector")
    st = _state(ctx.tid); st["_primary"] = cid; _save(ctx.tid, st)
    audit("connect.primary_crm", cid, {})
    return {"primary": cid}

def feed_facts(tid, demo):
    """Real counts of leads received through each path (never invented)."""
    out = {"demo": demo, "webhook_30d": 0, "email_30d": 0, "csv_total": 0, "last_lead_at": None, "total_30d": 0}
    if demo: return out
    try:
        from .. import db
        since = time.time() - 30 * 86400
        for r in db.all_("SELECT channel_in, COUNT(*) n, MAX(created_at) m FROM leads WHERE tenant_id=? AND is_test=0 AND created_at>? GROUP BY channel_in", (tid, since)):
            if r["channel_in"] in ("adf", "json", "webhook"): out["webhook_30d"] += r["n"]
            elif r["channel_in"] == "email": out["email_30d"] += r["n"]
            out["total_30d"] += r["n"]
            if r["m"] and (out["last_lead_at"] is None or r["m"] > out["last_lead_at"]): out["last_lead_at"] = r["m"]
        if out["last_lead_at"]: out["last_lead_at"] = datetime.datetime.fromtimestamp(out["last_lead_at"]).astimezone().isoformat(timespec="seconds")
    except Exception:
        pass
    try:
        from ..integrations.vinsolutions import store as vs
        L = [l for l in vs.leads(tid) if not l.get("test")]
        out["csv_total"] = len(L)
    except Exception:
        pass
    return out

def public_connector(ctx, cid, st=None, facts=None):
    c = CRM[cid]; st = st if st is not None else _state(ctx.tid); s = st.get(cid) or {}
    demo = ctx.demo
    facts = facts or feed_facts(ctx.tid, demo)
    has = (not demo) and vault.has_secret(ctx.tid, cid)
    primary = st.get("_primary")
    flowing = (facts["total_30d"] > 0 or facts["csv_total"] > 0)
    paths = []
    if c["auth"] != "none":
        paths.append({"kind": "api", "label": "Vendor API", "status": "awaiting_vendor_approval" if has else "needs_credentials",
                      "detail": "Credentials saved, encrypted. Dealer Bot makes no calls to the vendor until approved access exists." if has else "No credentials saved."})
    paths.append({"kind": "feed", "label": "Lead feed (ADF/XML or JSON webhook, forwarded email)", "status": "connected" if (facts["webhook_30d"] + facts["email_30d"]) > 0 else "needs_setup",
                  "detail": f"{facts['webhook_30d'] + facts['email_30d']} real leads in the last 30 days" if (facts["webhook_30d"] + facts["email_30d"]) else "No lead received yet. Add the store's intake address at your lead providers."})
    paths.append({"kind": "csv", "label": "CSV export (leads, Sold Log)", "status": "connected" if facts["csv_total"] > 0 else "needs_setup",
                  "detail": f"{facts['csv_total']} leads imported" if facts["csv_total"] else "No CSV imported yet."})
    mine = (primary == cid) or (cid == "generic" and primary in (None, "generic"))
    if mine and flowing and not demo: status, label = "connected", "Connected (feed / CSV)"
    elif has: status, label = "awaiting_vendor_approval", "Awaiting vendor approval"
    elif cid == "generic": status, label = "needs_credentials", "Waiting for first lead"
    else: status, label = "needs_credentials", "Needs credentials"
    if demo: status, label = ("needs_credentials" if cid != "generic" else "needs_credentials"), "DEMO store: not connected"
    return {"id": cid, "name": c["name"], "auth": c["auth"], "status": status, "status_label": label, "primary": bool(primary == cid),
            "fields": [{"key": k, "label": l, "secret": sec} for k, l, sec in c["fields"]], "login_fields": [{"key": k, "label": l, "secret": sec} for k, l, sec in LOGIN_FIELDS],
            "has_credentials": has, "saved_at": s.get("saved_at"), "login_only": bool(s.get("login_only")), "public_fields": s.get("public") or {},
            "paths": paths, "vendor_note": c["vendor_note"], "unlocks": c["unlocks"],
            "partner_claim": "Dealer Bot is not a partner of, certified by, or endorsed by this vendor."}

# ------------------------------------------------------------------ websites / feeds
def sites_get(tid): return read_json(os.path.join(_dir(tid), "sites.json"), {}) or {}

def save_sites(ctx, body, audit):
    from ..netguard import validate_url, Blocked
    urls, feed = body.get("urls") or [], (body.get("feed_url") or "").strip()
    if not isinstance(urls, list) or len(urls) > 4: raise CErr(400, "urls: up to 4 website addresses")
    clean, errs = [], []
    for u in urls:
        u = str(u).strip()
        if not u: continue
        if not re.match(r"^https?://", u): u = "https://" + u
        try: validate_url(u); clean.append(u[:300])
        except Blocked as e: errs.append(f"{u[:60]}: {e}")
        except Exception: errs.append(f"{u[:60]}: invalid address")
    if feed:
        try: validate_url(feed)
        except Blocked as e: errs.append(f"feed URL: {e}")
        except Exception: errs.append("feed URL: invalid address")
        if "@" in feed.split("//", 1)[-1].split("/")[0]: errs.append("feed URL: do not put a login in the address")
    if errs: raise CErr(400, "validation failed", errs)
    own = None
    if clean and getattr(ctx, "mode", None) == "account":
        from . import rivals as RV
        own = RV.set_own_website(ctx, clean[0])      # first address = the store's main website (the one the sync reads)
    with lock():
        doc = sites_get(ctx.tid); doc.update({"extra_sites": clean[1:] if own else clean, "feed_url": feed or None, "saved_at": now_iso(), "saved_by": ctx.actor})
        atomic_write(os.path.join(_dir(ctx.tid), "sites.json"), doc)
    audit("connect.sites_saved", None, {"sites": len(clean), "feed": bool(feed)})
    return {**doc, "website_url": own}

def fetch_feed(ctx, audit, scheduled=False):
    from .. import netguard
    from ..profit import gm as GM
    doc = sites_get(ctx.tid); url = doc.get("feed_url")
    if not url: raise CErr(400, "No inventory feed address saved")
    res = {"at": now_iso(), "ok": False, "reason": None, "units": None, "scheduled": scheduled}
    try:
        code, final, ctype, data = netguard._raw_get(url, "text/csv,text/plain,*/*", timeout=40, max_bytes=8 * 1024 * 1024)
        if code != 200: res["reason"] = f"The feed address answered HTTP {code}."
        else:
            text = data.decode("utf-8", "replace")
            if text.lstrip().startswith("<"): res["reason"] = "The feed returned a web page or XML, not CSV. Use a CSV export address."
            else:
                r = GM.import_inventory(ctx, text); res.update(ok=True, units=r.get("units"), note=r.get("note"))
    except GM.GErr as e: res["reason"] = e.msg
    except netguard.Blocked as e: res["reason"] = f"Address not allowed: {e}"
    except Exception as e: res["reason"] = "Could not read the feed: " + type(e).__name__
    with lock():
        doc = sites_get(ctx.tid); doc["feed_last"] = res; atomic_write(os.path.join(_dir(ctx.tid), "sites.json"), doc)
    audit("connect.feed_fetched", None, {"ok": res["ok"], "scheduled": scheduled})
    return res

def feed_resync_due(interval_s=6 * 3600):
    """Called by the scheduler: re-read saved CSV feed addresses about every 6 h."""
    from ..pricing.store import Scope
    from ..profit import engine as EN
    n = 0
    if not os.path.isdir(vault.STATE): return 0
    for tid in os.listdir(vault.STATE):
        try:
            doc = sites_get(tid)
            if not doc.get("feed_url"): continue
            last = (doc.get("feed_last") or {}).get("at")
            if last and (datetime.datetime.now().astimezone() - datetime.datetime.fromisoformat(last)).total_seconds() < interval_s: continue
            from ..pricing import analysis as _A
            cfg = read_json(os.path.join(_A.TENANTS_DIR, tid, "config.json"))
            if not cfg or not cfg.get("private"): continue
            ctx = EN.Ctx(tid, cfg, Scope(tid).ensure(), "6-hour resync", "gm", "account")
            fetch_feed(ctx, lambda *a, **k: None, scheduled=True); n += 1
        except Exception:
            continue
    return n
