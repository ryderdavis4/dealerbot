"""HTTP API for the VinSolutions integration, framework-agnostic: handle(method, path, query, headers, body) -> (status, headers, bytes).
Mounted by dealerbot/integrations/vinsolutions/vin_server.py (test/8096) and, as a 6-line additive patch documented in VINSOLUTIONS.md, by server.py.

Access model (same as the rest of Dealer Bot): the tenant id is an unguessable secret link; the inbound token is a separate secret.
Every response is JSON except export.csv. Nothing here sends mail/SMS or calls VinSolutions."""
import json, re, os, time, collections, threading
from . import store, inbound, outcomes, metrics, digest, outbound, example, adf

MAX_JSON = 64 * 1024
MAX_UPLOAD = 2_000_000
MAX_INBOUND = 1_000_000
_hits = collections.defaultdict(collections.deque); _hl = threading.Lock()
OUTBOUND_MODES = ("off", "csv", "bcc_dry_run")            # "api" is intentionally not selectable until credentials exist
CHECKLIST = [
    ("adf_address", "Your VinSolutions ADF/XML lead address", "Ask your VinSolutions admin/support. In Connect CRM it is listed with the lead source settings (ADF/XML email). We use it only to write activity notes back (optional)."),
    ("add_recipient", "Add our per-store lead address at each lead provider", "At CarGurus, Cars.com, Autotrader, TrueCar, your website vendor and Facebook lead ads, add our address as an ADDITIONAL ADF/XML recipient. Keep the VinSolutions address as is."),
    ("test_lead", "Send one test lead and see it in the inbox", "Use the test button below (labeled TEST, never counted in results), then ask one provider for a real test lead."),
    ("sold_export", "Export your Sold Log (CSV) so Results uses your real sales", "CRM tab > Dashboard > Sold Log > set dates > Export CSV (Manager-level CRM access needed). Upload it on the Money page."),
    ("dup_check", "Ask VinSolutions how duplicate leads are handled", "Confirm that a second ADF for an existing customer updates the record, not a duplicate, before any write-back is switched on."),
    ("api_partner", "API write-back and live status (optional, later)", "Needs Dealer Bot to be a VinSolutions Partner Program member AND you to enable us at Settings > Dealer Settings > Partner Enablement, and provide a service user. Not available yet."),
]


def _resp(code, obj, headers=None, raw=None, ctype="application/json; charset=utf-8"):
    h = {"Content-Type": ctype, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
    h.update(headers or {})
    return code, h, raw if raw is not None else json.dumps(obj, default=str).encode()


def _rate(key, limit, per=60):
    with _hl:
        q = _hits[key]; t = time.time()
        while q and q[0] < t - per:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(t); return True


def _platform_tenant(tid):
    try:
        from dealerbot import service
        return bool(service.tenant_row(tid))
    except Exception:
        return False


def _tenant_ok(tid):
    return bool(store.TID_RE.match(tid or "")) and (os.path.isfile(os.path.join(store.data_root(), tid, "config.json")) or os.path.isfile(os.path.join(store.ROOT, "tenants", tid, "config.json")) or _platform_tenant(tid))


def status_view(tid, domain=None):
    writable = tid.startswith("t_") or os.environ.get("DEALERBOT_VIN_ALLOW_PUBLIC_WRITES") == "1"
    tok = store.ensure_token(tid) if writable else None       # public showcase stores never get an inbound address
    cfg = store.load_cfg(tid)
    leads = [l for l in store.leads(tid)]
    real = [l for l in leads if not l.get("test")]
    o = store.outcomes(tid)
    steps = dict(cfg.get("steps") or {})
    auto = {"adf_address": bool(cfg.get("crm_adf_address")), "test_lead": any(l.get("test") for l in leads) or bool(real), "sold_export": bool(o["rows"])}
    items = []
    for k, title, how in CHECKLIST:
        done = bool(steps.get(k) or auto.get(k))
        items.append({"key": k, "title": title, "how": how, "done": done, "manual": k not in auto, "blocked": k == "api_partner"})
    connected = bool(real) and any(x["key"] == "add_recipient" and x["done"] for x in items)
    return {"tenant": tid, "writable": writable, "crm": "VinSolutions (Cox Automotive Connect CRM)", "inbound_address": inbound.address_for(tok, domain) if tok else None, "inbound_webhook_path": f"/api/vin/inbound/{tok}" if tok else None,
            "inbound_domain_is_placeholder": (domain or inbound.INBOUND_DOMAIN) == inbound.INBOUND_DOMAIN,
            "state": "connected_inbound" if connected else "requires_setup", "checklist": items,
            "counts": {"real_leads": len(real), "test_leads": len(leads) - len(real), "outcome_rows": len(o["rows"]), "imports": len(o["imports"])},
            "config": {"crm_adf_address": cfg["crm_adf_address"], "manager_email": cfg["manager_email"], "outbound_mode": cfg["outbound_mode"], "missed_after_minutes": cfg["missed_after_minutes"], "influence_days": cfg["influence_days"]},
            "outbound": outbound.adapter_status(tid), "requires": "VinSolutions credentials + partner enablement for anything beyond email/CSV",
            "disclaimer": "Dealer Bot is not a VinSolutions or Cox Automotive partner. No connection to a real VinSolutions account exists until a dealer supplies credentials and a partner agreement is in place."}


TEST_ADF = """<?xml version="1.0"?><?adf version "1.0"?><adf><prospect><id sequence="1" source="Dealer Bot TEST">TEST-{n}</id><requestdate>{ts}</requestdate>
<vehicle interest="buy" status="new"><year>2026</year><make>Chevrolet</make><model>Equinox</model><trim>LT</trim><stock>TEST</stock></vehicle>
<customer><contact><name part="first">Test</name><name part="last">Lead {n}</name><email>test.lead.{n}@example.com</email><phone>415-555-0100</phone></contact>
<comments>TEST LEAD created by the Dealer Bot setup wizard. Not a real shopper. Excluded from all results.</comments></customer>
<vendor><vendorname>Test</vendorname></vendor><provider><name part="full">Dealer Bot TEST</name></provider></prospect></adf>"""


def handle(method, path, query, headers, body, host_domain=None):
    parts = [p for p in path.split("/") if p][2:]           # drop 'api','vin'
    try:
        # ---- public inbound webhook (token is the credential)
        if parts[:1] == ["inbound"] and len(parts) == 2:
            if method != "POST":
                return _resp(405, {"error": "POST only"})
            tok = parts[1]
            if not _rate("in:" + tok, 60):
                return _resp(429, {"error": "rate limited"})
            tid = store.find_tenant_by_token(tok)
            if not tid:
                return _resp(404, {"error": "unknown inbound token"})
            if len(body) > MAX_INBOUND:
                return _resp(413, {"error": "too large"})
            try:
                r = inbound.ingest(tid, body)
            except (ValueError, adf.ADFError) as e:
                return _resp(422, {"error": "not a lead", "detail": str(e)[:200]})
            return _resp(202, {"created": [{"id": l["id"], "name": f"{l['first']} {l['last']}".strip(), "source": l["source"]} for l in r["created"]], "duplicates": r["duplicates"], "format": r["format"]})
        if not parts:
            return _resp(404, {"error": "not found"})
        tid, rest = parts[0], parts[1:]
        if tid == example.EXAMPLE_ID:                           # simulated example: read-only
            if method == "GET" and rest[:1] == ["money"]:
                d = example.build(); m = metrics.compute(tid, days=int((query.get("days") or ["30"])[0]) if str((query.get("days") or ["30"])[0]).isdigit() else 30, data=d, simulated=True, market=(None, None))
                return _resp(200, m)
            if method == "GET" and rest[:1] == ["digest"]:
                d = example.build(); m = metrics.compute(tid, days=7, data=d, simulated=True, market=(None, None))
                return _resp(200, digest.build(tid, "Example Motors (simulated)", m=m))
            return _resp(405, {"error": "the simulated example tenant is read-only"})
        if not _tenant_ok(tid):
            return _resp(404, {"error": "tenant not found"})
        if not _rate("t:" + tid, 240):
            return _resp(429, {"error": "rate limited"})
        if method == "GET":
            if rest == ["status"]:
                return _resp(200, status_view(tid, host_domain))
            if rest == ["money"]:
                days = int(query["days"][0]) if query.get("days") and query["days"][0].isdigit() and 1 <= int(query["days"][0]) <= 365 else 30
                return _resp(200, metrics.compute(tid, days=days))
            if rest == ["leads"]:
                return _resp(200, {"leads": store.leads(tid)[:500], "activity": store.activity(tid)[-3000:]})
            if rest == ["digest"]:
                cfg = store.load_cfg(tid); name = (store_name(tid))
                return _resp(200, digest.build(tid, name))
            if rest == ["export.csv"]:
                txt, n = outbound.export_csv(tid)
                return _resp(200, None, {"Content-Disposition": f'attachment; filename="dealerbot-activity-{tid[:12]}.csv"', "X-Row-Count": str(n)}, raw=txt.encode(), ctype="text/csv; charset=utf-8")
            if rest == ["outbox"]:
                return _resp(200, {"dry_run": True, "sent": 0, "items": [{k: v for k, v in b.items() if k != "adf_xml"} for b in store.outbox(tid)[-50:]]})
            return _resp(404, {"error": "not found"})
        if method != "POST":
            return _resp(405, {"error": "method not allowed"})
        if not tid.startswith("t_") and os.environ.get("DEALERBOT_VIN_ALLOW_PUBLIC_WRITES") != "1":
            return _resp(403, {"error": "read-only: this is a public showcase store. Create your own dealership in setup to connect lead sources and import data."})
        if rest == ["test-lead"]:
            n = len(store.leads(tid)) + 1
            from . import store as st
            r = inbound.ingest(tid, TEST_ADF.format(n=n, ts=st.now_iso()).encode(), is_test=True)
            return _resp(201, {"test": True, "note": "TEST lead created. It is excluded from results and never sent to a CRM.", "created": [l["id"] for l in r["created"]]})
        if rest in (["outcomes", "preview"], ["outcomes", "import"]):
            if len(body) > MAX_UPLOAD:
                return _resp(413, {"error": "file too large (2 MB max)"})
            fn = (query.get("filename") or ["upload.csv"])[0][:100]
            try:
                if rest[1] == "preview":
                    p = outcomes.parse_csv(body, fn); p["rows"] = p["rows"][:5]
                    return _resp(200, p)
                return _resp(200, outcomes.import_csv(tid, body, fn))
            except ValueError as e:
                return _resp(422, {"error": str(e)})
        if rest == ["activity"]:
            j = json.loads(body.decode() or "{}") if len(body) <= MAX_JSON else None
            if not isinstance(j, dict):
                return _resp(400, {"error": "JSON object expected"})
            allowed = {"kind", "lead_id", "delivery", "summary", "subject", "at", "action_id", "unit", "from_price", "to_price", "competitor", "by", "basis"}
            ev = {k: v for k, v in j.items() if k in allowed}
            if ev.get("delivery") == "sent" and not j.get("confirm_sent"):
                return _resp(422, {"error": "delivery 'sent' requires confirm_sent=true (only log what actually left the system)"})
            try:
                return _resp(201, store.add_activity(tid, ev))
            except ValueError as e:
                return _resp(422, {"error": str(e)})
        if rest == ["config"]:
            j = json.loads(body.decode() or "{}") if len(body) <= MAX_JSON else None
            if not isinstance(j, dict):
                return _resp(400, {"error": "JSON object expected"})
            cfg = store.load_cfg(tid); errs = []
            for k in ("crm_adf_address", "manager_email"):
                if k in j:
                    v = str(j[k]).strip()
                    if v and not re.match(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$", v):
                        errs.append(f"{k}: not an email address")
                    else:
                        cfg[k] = v[:200]
            if "outbound_mode" in j:
                if j["outbound_mode"] == "api":
                    errs.append("outbound_mode 'api' is blocked: requires VinSolutions partner credentials")
                elif j["outbound_mode"] not in OUTBOUND_MODES:
                    errs.append("outbound_mode must be one of " + ", ".join(OUTBOUND_MODES))
                elif j["outbound_mode"] == "bcc_dry_run" and not cfg.get("crm_adf_address") and not j.get("crm_adf_address"):
                    errs.append("bcc_dry_run needs crm_adf_address first")
                else:
                    cfg["outbound_mode"] = j["outbound_mode"]
            for k, lo, hi in (("missed_after_minutes", 5, 1440), ("influence_days", 1, 60)):
                if k in j:
                    if isinstance(j[k], int) and lo <= j[k] <= hi:
                        cfg[k] = j[k]
                    else:
                        errs.append(f"{k}: integer {lo}-{hi}")
            if "steps" in j and isinstance(j["steps"], dict):
                cfg["steps"] = {k: bool(v) for k, v in j["steps"].items() if k in [c[0] for c in CHECKLIST] and k != "api_partner"}
            if errs:
                return _resp(400, {"error": "validation failed", "details": errs})
            store.save_cfg(tid, cfg)
            return _resp(200, status_view(tid, host_domain))
        if rest == ["outbox", "build"]:
            try:
                return _resp(200, {"added": outbound.enqueue_dry_run(tid, store_name(tid)), "sent": 0, "dry_run": True})
            except outbound.NotEnabled as e:
                return _resp(409, {"error": str(e)})
        if rest == ["digest", "save"]:
            d = digest.build(tid, store_name(tid)); return _resp(200, {"saved": digest.save_draft(tid, d), "sent": False})
        return _resp(404, {"error": "not found"})
    except json.JSONDecodeError:
        return _resp(400, {"error": "invalid JSON"})
    except ValueError as e:
        return _resp(400, {"error": str(e)[:200]})


def store_name(tid):
    try:
        from dealerbot import engine
        c = engine.load_config(tid) or {}
        return c.get("store_name") or tid
    except Exception:
        return tid
