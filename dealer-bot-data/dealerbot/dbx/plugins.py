"""Connection layer: four plugin cards per store (website, VinSolutions, Tekion, vAuto) with HONEST states.
  not_connected            - nothing set up yet
  connected_site           - Dealer Bot read the store's own public website (inventory + advertised prices)
  connected_adf            - ADF/XML lead feed: a test ADF lead was accepted for this store, or real ADF leads arrived (30 days)
  connected_file           - an export file was imported (vAuto inventory / pricing CSV, or an inventory CSV)
  awaiting_vendor_approval - Direct API: requires the vendor's partner approval. Not available; Dealer Bot makes NO vendor API calls.
VinSolutions, Tekion and vAuto are trademarks of their owners. Dealer Bot is not affiliated with, a partner of, or certified by them or Cox Automotive.
Nothing here sends anything to a customer."""
import os, json, time, datetime
from . import vault
from ..pricing.store import read_json, atomic_write, now_iso, lock

TRADEMARK = "VinSolutions, Tekion and vAuto are trademarks of their owners; Dealer Bot is not affiliated."
STATE_LABEL = {"not_connected": "Not connected", "connected_site": "Connected (website read)", "connected_adf": "Connected (ADF lead feed)",
               "connected_file": "Connected (file import)", "awaiting_vendor_approval": "Direct API: awaiting vendor approval", "demo": "DEMO: simulated", "reading": "Reading now",
               "read_failed": "Read failed", "signed_in": "Signed in", "saved_unverified": "Credentials saved, login not yet verified", "needs_code": "Needs code",
               "needs_person": "Needs a person", "login_failed": "Login failed", "signing_in": "Signing in…"}
PLUGINS = {
    "website": {"name": "Your website", "kind": "Inventory and advertised prices", "feeds": ["pricing", "posts"],
                "api": None},
    "vinsolutions": {"name": "VinSolutions", "kind": "CRM", "vendor": "VinSolutions (Cox Automotive)", "feeds": ["crm"],
                     "api": "Optional later: direct API. Requires VinSolutions partner approval (not applied for yet). Dealer Bot is not a VinSolutions partner, so no API calls are made."},
    "tekion": {"name": "Tekion", "kind": "CRM / DMS", "vendor": "Tekion", "feeds": ["crm"],
               "api": "Optional later: direct API. Requires Tekion partner approval (not applied for). Dealer Bot is not a Tekion partner, so no API calls are made."},
    "vauto": {"name": "vAuto", "kind": "Inventory and pricing tool (Cox Automotive)", "vendor": "vAuto (Cox Automotive)", "feeds": ["pricing"],
              "api": "Optional later: direct API. Requires Cox Automotive / vAuto partner approval (not applied for). Dealer Bot is not a Cox Automotive partner, so no API calls are made."},
}
ORDER = ["website", "vinsolutions", "tekion", "vauto"]

class PlugErr(Exception):
    def __init__(self, code, msg, details=None): self.code, self.msg, self.details = code, msg, details

def _p(tid): return os.path.join(vault.STATE, tid, "plugins.json")
def _state(tid): return read_json(_p(tid), {}) or {}
def _save(tid, st): atomic_write(_p(tid), st)

def _tenants_dir():
    from ..pricing import api as PA
    return PA.A.TENANTS_DIR

def _website(ctx):
    tdir = os.path.join(_tenants_dir(), ctx.tid)
    inv = read_json(os.path.join(tdir, "inventory.json"), {}) or {}
    status = read_json(os.path.join(tdir, "status.json"), {}) or {}
    cfg = read_json(os.path.join(tdir, "config.json"), {}) or {}
    own = (status.get("stores") or {}).get("own") or {}
    units = len(inv.get("units") or [])
    src = inv.get("source") or ("website" if units else None)
    hours = int(cfg.get("refresh_hours") or 6)
    last = own.get("captured_at") or inv.get("captured_at")
    nxt = None
    fin = status.get("last_run_finished")
    if fin:
        try: nxt = (datetime.datetime.fromisoformat(fin) + datetime.timedelta(hours=hours)).isoformat(timespec="seconds")
        except ValueError: pass
    job = None
    try:
        from . import rivals as RV
        job = RV.job_running(cfg)
    except Exception: pass
    file_src = src in ("csv_upload", "vauto_file") or cfg.get("own_feed") == "csv"
    if ctx.demo: state = "demo"
    elif job: state = "reading"
    elif units and not file_src: state = "connected_site"
    elif units and file_src: state = "connected_file"
    elif own.get("status") in ("error", "blocked", "needs_feed", "partial") or own.get("errors"): state = "read_failed"
    else: state = "not_connected"
    reasons = [str(e) if not isinstance(e, dict) else (e.get("reason") or json.dumps(e))[:200] for e in (own.get("errors") or [])][:4]
    return {"state": state, "url": cfg.get("website_url") if not ctx.demo else None, "units": units, "with_price": sum(1 for u in inv.get("units") or [] if u.get("advertised_price_with_fees") or u.get("advertised_headline_price")),
            "last_read": last, "next_read": nxt, "refresh_hours": hours, "source": "csv / vAuto file" if file_src else ("website read" if units else None),
            "platform": own.get("platform") or (inv.get("store") or {}).get("platform"), "reasons": reasons, "reading": bool(job),
            "how": "Dealer Bot reads your public website's inventory pages (robots.txt and crawl delays honored), de-duplicates by VIN and keeps a price history for every unit."}

def _crm_plugin(ctx, cid, st, facts, out_cfg, base):
    s = st.get(cid) or {}
    test = s.get("test")
    real = (facts.get("adf_30d") or 0) + (facts.get("email_30d") or 0)
    enabled = bool(s.get("enabled"))
    if ctx.demo: state = "demo"
    elif enabled and (test or real): state = "connected_adf"
    else: state = "not_connected"
    out_mode = out_cfg.get("mode") if out_cfg.get("crm") == cid else None
    return {"state": state, "enabled": enabled, "enabled_at": s.get("enabled_at"), "test": test, "real_adf_30d": real if not ctx.demo else 0, "last_adf_at": facts.get("last_adf_at") if not ctx.demo else None,
            "outbound": {"mode": out_mode or "off", "label": ("ADF/XML to your " + PLUGINS[cid]["name"] + " webhook" if out_mode == "webhook" else "ADF email (OFF until an email provider is configured)" if out_mode == "email" else "Off (set it up in CRM → step 4)")},
            "setup": base, "note": ("The store's ADF webhook is shared by every lead source, so real ADF leads are counted for the store, not per vendor." if not ctx.demo else "DEMO store: not connected.")}

def connections(ctx, base_url=None):
    from ..crm import service as CS
    st = _state(ctx.tid) if not ctx.demo else {}
    facts = CS.inbound_facts(ctx.tid) if not ctx.demo else {}
    out_cfg = CS.public_cfg(ctx.tid) if not ctx.demo else {}
    setup = None
    if ctx.mode == "account" and base_url:
        try:
            from .. import service
            t = service.tenant_row(ctx.tid)
            if t: setup = {k: v for k, v in CS.inbound_info(t, base_url).items() if k in ("adf_url", "email_address", "email_format", "email_status", "email_note", "auth")}
        except Exception: setup = None
    w = _website(ctx)
    plugs = {"website": w}
    for cid in ("vinsolutions", "tekion"): plugs[cid] = _crm_plugin(ctx, cid, st, facts, out_cfg, setup)
    v = st.get("vauto") or {}
    plugs["vauto"] = {"state": "demo" if ctx.demo else ("connected_file" if v.get("last_import") else "not_connected"), "last_import": v.get("last_import"),
                      "feed_note": "Scheduled feed: if vAuto (or your IT) can publish the export as a CSV file at a URL, add it as the inventory feed address in Connection details; it is re-imported on the read cadence.",
                      "how": "Export your vAuto inventory (or pricing) report as CSV and upload it. Matched VINs get the file's unit cost for margin and floor checks; if Dealer Bot cannot read your website, the file becomes your inventory."}
    try:
        from ..opmode import core as OPC
        ops = {o["platform"]: o for o in OPC.status(ctx)["platforms"]}
    except Exception:
        ops = {}
    out = []
    for k in ORDER:
        d = PLUGINS[k]; x = plugs[k]
        label = STATE_LABEL.get(x["state"], x["state"])
        o = ops.get(k if k != "website" else "website_admin")
        if o and not ctx.demo:
            x["operator"] = o
            x["fallback"] = {"state": x["state"], "label": label}
            os_ = o["status"]
            if os_ == "signed_in": x["state"], label = "signed_in", "Signed in to " + d["name"] + (" (last verified " + OPC._ct(o["last_verified"]) + ")" if o.get("last_verified") else "")
            elif os_ in ("saved_unverified", "needs_code", "needs_person", "login_failed", "signing_in") and not x["state"].startswith("connected"): x["state"], label = os_, o["label"]
        x.update({"id": k, "name": d["name"], "kind": d["kind"], "feeds": d["feeds"], "label": label,
                  "api": ({"state": "optional_later", "label": d["api"]} if d["api"] else None)})
        out.append(x)
    connected = [x["id"] for x in out if x["state"].startswith("connected") or x["state"] == "signed_in"]
    return {"plugins": out, "connected": connected, "demo": ctx.demo, "mode": ctx.mode, "can_manage": ctx.mode == "account" and ctx.role in ("gm", "gsm"),
            "trademark": TRADEMARK, "rule": "Dealer Bot runs it; your managers approve what matters.",
            "feeds": {"pricing": ["website", "vauto"], "crm": ["vinsolutions", "tekion"], "posts": ["website"]}, "generated_at": now_iso()}

def _need(ctx):
    if ctx.mode != "account": raise PlugErr(403, "The DEMO store is read-only. Create your store to connect real systems.")
    if ctx.role not in ("gm", "gsm"): raise PermissionError("Only the GM or GSM can change connections")

def enable(ctx, cid, on=True):
    _need(ctx)
    if cid not in ("vinsolutions", "tekion"): raise PlugErr(404, "unknown plugin")
    with lock():
        st = _state(ctx.tid); s = st.setdefault(cid, {})
        s.update(enabled=bool(on), enabled_at=now_iso() if on else None, enabled_by=ctx.actor); _save(ctx.tid, st)
    return {"ok": True}

SAMPLE_ADF = """<?xml version="1.0" encoding="UTF-8"?>
<?adf version="1.0"?>
<adf><prospect status="new"><requestdate>{now}</requestdate>
<vehicle interest="buy" status="new"><year>{year}</year><make>{make}</make><model>{model}</model><trim>{trim}</trim></vehicle>
<customer><contact><name part="first">Test</name><name part="last">{vendor} ADF test</name><email>adf.test@example.com</email><phone type="voice">+14155550100</phone></contact>
<comments>TEST LEAD from the {vendor} connection test in Dealer Bot. Fictional person. Never contacted.</comments></customer>
<vendor><vendorname>{store}</vendorname></vendor><provider><name part="full">{vendor} (connection test)</name></provider></prospect></adf>"""

def test_adf(ctx, cid):
    """Runs a sample ADF/XML document through the same ADF parser and lead pipeline the store's webhook uses, as a TEST lead
    (is_test=1: drafts go to the test outbox only, never sent, never pushed to a CRM). Confirms it arrived."""
    _need(ctx)
    if cid not in ("vinsolutions", "tekion"): raise PlugErr(404, "unknown plugin")
    from .. import intake, service, db, security
    ok, _ = security.LIMITER.hit("adftest:" + ctx.tid, 30, 3600)
    if not ok: raise PlugErr(429, "Too many connection tests this hour")
    veh = {"year": "2026", "make": "Chevrolet", "model": "Equinox", "trim": "LT"}
    try:
        inv = read_json(os.path.join(_tenants_dir(), ctx.tid, "inventory.json"), {}) or {}
        u = next((u for u in inv.get("units") or [] if u.get("model")), None)
        if u: veh = {"year": str(u.get("year") or ""), "make": u.get("make") or "", "model": u.get("model") or "", "trim": u.get("trim") or ""}
    except Exception: pass
    from xml.sax.saxutils import escape as e
    xml = SAMPLE_ADF.format(now=now_iso(), vendor=PLUGINS[cid]["name"], store=e(ctx.cfg.get("store_name") or ""), **{k: e(v) for k, v in veh.items()})
    lead = intake.parse_adf(xml.encode())
    lead["source"] = f"TEST · {PLUGINS[cid]['name']} ADF"
    lid, _dup = service.create_lead(ctx.tid, lead, "adf", None, True, None, xml.encode())
    r = db.one("SELECT id, created_at, first, last, source, is_test FROM leads WHERE id=? AND tenant_id=?", (lid, ctx.tid))
    if not r: raise PlugErr(500, "The test lead did not arrive")
    rec = {"at": now_iso(), "lead_id": lid, "arrived_at": datetime.datetime.fromtimestamp(r["created_at"]).astimezone().isoformat(timespec="seconds"),
           "name": f"{r['first']} {r['last']}", "source": r["source"], "vehicle": " ".join(v for v in veh.values() if v), "is_test": bool(r["is_test"])}
    with lock():
        st = _state(ctx.tid); s = st.setdefault(cid, {})
        s["test"] = rec
        if not s.get("enabled"): s.update(enabled=True, enabled_at=now_iso(), enabled_by=ctx.actor)
        _save(ctx.tid, st)
    return {"ok": True, "test": rec, "note": "Test ADF lead parsed and stored (marked TEST, fictional, never contacted, never sent to a CRM). Real leads arrive when your CRM or lead provider posts ADF to the webhook URL."}

def vauto_import(ctx, csv_text, via=None):
    _need(ctx)
    from ..profit import gm as GM
    tdir = os.path.join(_tenants_dir(), ctx.tid)
    inv = read_json(os.path.join(tdir, "inventory.json"), {}) or {}
    site_units = [u for u in inv.get("units") or []] if inv.get("source") not in ("csv_upload", "vauto_file") else []
    headers, rd = GM._read_csv(csv_text)
    c = GM._cols(headers, GM.INV_ALIAS)
    if site_units:
        if not ({"vin", "stock"} & set(c)): raise PlugErr(422, "The vAuto file needs a VIN or Stock # column.", {"headers_found": headers[:30]})
        by_vin = {u.get("vin"): u for u in site_units}; by_stock = {(u.get("stock_number") or "").upper(): u for u in site_units if u.get("stock_number")}
        costs, matched, unmatched, rows = {}, 0, 0, 0
        ts = now_iso()
        import re as _re
        for row in rd:
            if not any(x.strip() for x in row): continue
            rows += 1
            g = lambda k: (row[c[k]].strip() if k in c and c[k] < len(row) else "")
            vin = _re.sub(r"[^A-Za-z0-9]", "", g("vin")).upper()
            u = by_vin.get(vin) or by_stock.get(g("stock").upper())
            if not u: unmatched += 1; continue
            matched += 1
            cv = GM._money(g("cost"))
            if cv is not None and cv > 0: costs[u["vin"]] = {"cost": round(cv, 2), "floor": None, "holdback": None, "note": "vAuto export file", "updated_at": ts, "updated_by": ctx.actor}
        if costs:
            with lock():
                cur = read_json(ctx.scope.p("costs.json"), {}) or {}
                for k, v in costs.items():
                    if (cur.get(k) or {}).get("note") not in (None, "inventory upload", "vAuto export file"): continue   # never overwrite a cost the dealer typed
                    cur[k] = {**(cur.get(k) or {}), **v}
                atomic_write(ctx.scope.p("costs.json"), cur)
        res = {"mode": "merge", "rows": rows, "matched": matched, "unmatched": unmatched, "costs_imported": len(costs),
               "summary": f"{rows} rows read: {matched} matched your website inventory by VIN / stock #, {unmatched} not on your website, {len(costs)} unit costs imported. Advertised prices still come from your website."}
    else:
        r = GM.import_inventory(ctx, csv_text)
        p = os.path.join(tdir, "inventory.json")
        with lock():
            doc = read_json(p, {}) or {}
            doc["source"] = "vauto_file"; doc.setdefault("store", {})["platform"] = "vAuto (signed in)" if via else "vAuto export (file)"
            for u in doc.get("units") or []: u["advertised_headline_label"] = "Price from vAuto file"
            atomic_write(p, doc)
        res = {"mode": "inventory", "rows": r["units"] + r.get("rejected_count", 0), "units": r["units"], "with_price": r["with_price"], "costs_imported": r["costs_imported"], "rejected": r["rejected"],
               "summary": f"{r['units']} vehicles loaded from the vAuto file ({r['with_price']} with a price, {r['costs_imported']} unit costs). Price matching now compares these prices with same-brand rivals."}
    rec = {"at": now_iso(), "by": ctx.actor, "via": via or "file upload", **{k: v for k, v in res.items() if k != "rejected"}}
    with lock():
        st = _state(ctx.tid); st.setdefault("vauto", {})["last_import"] = rec; _save(ctx.tid, st)
    return {"ok": True, **res, "note": ("Read from vAuto while signed in (ACTUAL)." if via else "Imported from your file (ACTUAL).") + " Nothing was sent and nothing changed on any website."}

def route(h, method, ctx, p, body_fn, base_url):
    g = method == "GET"
    if p == ["connections"] and g: return connections(ctx, base_url)
    if len(p) == 3 and p[0] == "connections" and not g:
        cid, act = p[1], p[2]
        if act == "enable": b = body_fn(); return {**enable(ctx, cid, b.get("on", True) is not False), **connections(ctx, base_url)}
        if act == "test": body_fn(); return {**test_adf(ctx, cid), "connections": connections(ctx, base_url)}
        if cid == "vauto" and act == "import":
            from ..profit import gm as GM
            b = GM.big_body(h)
            return {**vauto_import(ctx, str(b.get("csv") or "")), "connections": connections(ctx, base_url)}
    return None
