"""GM self-serve layer: targets vs pace, CSV onboarding (inventory / leads), go-live checklist. Nothing here sends anything.
Every number is either typed by the GM (USER INPUT), read from an upload (ACTUAL / MEASURED), or DEMO on the fictional store; pace is a straight-line run-rate (ESTIMATED), not a forecast."""
import os, io, re, csv, json, datetime, calendar, hashlib
from ..pricing import analysis as A
from ..pricing.store import read_json, atomic_write, now_iso, lock
from . import engine as EN, make_demo

MAX_UPLOAD = 2 * 1024 * 1024
DEMO_TARGETS = {"units": 12, "gross": 24000}

class GErr(Exception):
    def __init__(self, code, msg, details=None): self.code, self.msg, self.details = code, msg, details

def big_body(h, limit=MAX_UPLOAD):
    ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if ctype != "application/json": raise GErr(415, "Content-Type must be application/json")
    try: n = int(h.headers.get("Content-Length") or "-1")
    except ValueError: n = -1
    if n < 0: raise GErr(411, "Content-Length required")
    if n > limit: raise GErr(413, f"file too large ({limit // 1024 // 1024} MB max)")
    try: j = json.loads(h.rfile.read(n).decode("utf-8", "replace")) if n else {}
    except ValueError: raise GErr(400, "invalid JSON")
    if not isinstance(j, dict): raise GErr(400, "JSON object expected")
    return j

def _num(x, lo, hi, name, allow_none=True):
    if x in (None, ""):
        if allow_none: return None
        raise GErr(400, f"{name} required")
    try: v = float(str(x).replace(",", "").replace("$", "").strip())
    except ValueError: raise GErr(400, f"{name}: a number is required")
    if v != v or v < lo or v > hi: raise GErr(400, f"{name}: must be between {lo:,} and {hi:,}")
    return v

# ------------------------------------------------------------------ targets + pace
def month_key(now=None):
    n = now or datetime.datetime.now().astimezone(); return f"{n.year}-{n.month:02d}"

def get_targets(ctx):
    t = read_json(ctx.scope.p("targets.json"), {}) or {}
    return t

def set_targets(ctx, b):
    if ctx.role not in ("gm", "gsm"): raise PermissionError("Only the GM or GSM can set targets")
    cur = get_targets(ctx)
    if "units" in b: cur["units"] = _num(b.get("units"), 1, 5000, "monthly unit target")
    if "gross" in b: cur["gross"] = _num(b.get("gross"), 100, 50_000_000, "monthly gross target")
    if "mtd_units" in b: cur["mtd_units"] = _num(b.get("mtd_units"), 0, 5000, "units sold this month")
    if "mtd_gross" in b: cur["mtd_gross"] = _num(b.get("mtd_gross"), 0, 50_000_000, "gross this month")
    if "mtd_units" in b or "mtd_gross" in b: cur["mtd_month"] = month_key(); cur["mtd_at"] = now_iso()
    cur["updated_at"] = now_iso(); cur["updated_by"] = ctx.actor
    with lock(): atomic_write(ctx.scope.p("targets.json"), {k: v for k, v in cur.items() if v is not None})
    EN.ACT.audit(ctx.scope, ctx.actor, "gm.targets", "targets", None, {k: cur.get(k) for k in ("units", "gross", "mtd_units", "mtd_gross")})
    return pace(ctx)

def _sold_rows(ctx):
    if ctx.demo:
        from ..integrations.vinsolutions import example
        return example.build()["outcomes"]["rows"], "DEMO", "Simulated Sold Log (fictional)"
    try:
        from ..integrations.vinsolutions import store as vs
        return vs.outcomes(ctx.tid)["rows"], "MEASURED", "your imported CRM Sold Log"
    except Exception:
        return [], "MEASURED", "your imported CRM Sold Log"

def pace(ctx):
    now = datetime.datetime.now().astimezone()
    dim = calendar.monthrange(now.year, now.month)[1]
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elapsed = max(0.5, (now - start).total_seconds() / 86400); left = max(0.0, dim - elapsed)
    t = get_targets(ctx); demo_t = False
    tu, tg = t.get("units"), t.get("gross")
    if ctx.demo and tu is None and tg is None:
        tu, tg, demo_t = DEMO_TARGETS["units"], DEMO_TARGETS["gross"], True
    ttag = "DEMO" if demo_t else "USER INPUT"
    rows, rtag, rsrc = _sold_rows(ctx)
    ms = start
    sold = []
    for r in rows:
        if r.get("status") != "sold": continue
        d = EN.parse_dt(r.get("date"))
        if d and d >= ms: sold.append(r)
    src = None; su = sg = None; gross_rows = 0
    if sold:
        su = len(sold); gr = [r for r in sold if r.get("gross") is not None]; gross_rows = len(gr); sg = sum(r["gross"] for r in gr) if gr else None
        src = {"kind": "sold_log", "tag": rtag, "label": f"{su} sold this month in {rsrc}" + (f"; gross on {gross_rows} of {su} rows" if gross_rows != su else ""), "gross_rows": gross_rows}
    elif t.get("mtd_month") == month_key(now) and t.get("mtd_units") is not None:
        su, sg = t["mtd_units"], t.get("mtd_gross")
        src = {"kind": "typed", "tag": "USER INPUT", "label": f"typed by you {t.get('mtd_at', '')[:16].replace('T', ' ')}", "gross_rows": None}
    asm = EN.assumptions(ctx); lcr = asm["lead_close_rate_pct"]; afg = asm["avg_front_gross"]
    try:
        leads, lsrc, lconn = EN._leads(ctx); states, med, n_rt = EN._lead_states(leads)
        work = len(states["hot"]) + len(states["at_risk"]) + len(states["follow_up"]); react = len(states["reactivation"])
    except Exception:
        leads, lconn, work, react = [], False, 0, 0
    out = {"month": month_key(now), "days_in_month": dim, "days_elapsed": round(elapsed, 1), "days_left": round(left, 1), "generated_at": now_iso(),
           "targets": {"units": tu, "gross": tg, "tag": ttag if (tu is not None or tg is not None) else None, "demo": demo_t, "set": tu is not None or tg is not None, "updated_at": t.get("updated_at")},
           "so_far": {"units": su, "gross": sg, "source": src}, "can_set": ctx.role in ("gm", "gsm")}
    if src is None or (tu is None and tg is None):
        out["state"] = "needs_targets" if (tu is None and tg is None) else "needs_mtd"
        out["note"] = "Enter your monthly unit and gross targets to see the gap." if out["state"] == "needs_targets" else "Enter units sold and gross so far this month (or import your CRM Sold Log) to see your pace."
        out["lead_math"] = _lead_math(None, lcr, afg, work, react, lconn)
        return out
    out["state"] = "ok"
    ru = su / elapsed * dim; rg = (sg / elapsed * dim) if sg is not None else None
    u = {"target": tu, "sold": su, "remaining": max(0.0, tu - su) if tu is not None else None, "per_day_now": round(su / elapsed, 2), "run_rate": round(ru, 1)}
    if tu is not None:
        u["per_day_needed"] = round(max(0.0, tu - su) / left, 2) if left > 0.05 else None
        u["gap_at_run_rate"] = round(tu - ru, 1); u["pct_of_target"] = round(100 * su / tu, 1); u["pct_of_month"] = round(100 * elapsed / dim, 1)
    g = {"target": tg, "so_far": sg, "run_rate": round(rg) if rg is not None else None}
    if tg is not None and sg is not None:
        g["remaining"] = max(0.0, tg - sg); g["gap_at_run_rate"] = round(tg - rg); g["pct_of_target"] = round(100 * sg / tg, 1)
        g["per_day_needed"] = round(g["remaining"] / left) if left > 0.05 else None
        if tu is not None and u["remaining"] and u["remaining"] > 0: g["gross_per_remaining_unit"] = round(g["remaining"] / u["remaining"])
    if su and sg is not None and su > 0: g["avg_gross_per_unit_so_far"] = round(sg / su)
    out["units"], out["gross"] = u, g
    out["lead_math"] = _lead_math(u.get("remaining") if tu is not None else None, lcr, afg, work, react, lconn)
    return out

def _lead_math(remaining, lcr, afg, work, react, lconn):
    m = {"connected": lconn, "workable_leads": work, "stale_leads": react, "close_rate_pct": lcr["value"], "close_rate_tag": lcr["tag"], "avg_gross": afg["value"], "avg_gross_tag": afg["tag"]}
    if lcr["value"] is None:
        m["needs"] = "Enter your lead-to-sale rate (Profit calculator) so leads can be turned into units."; return m
    r = lcr["value"] / 100
    m["pipeline_units"] = round(work * r, 1)
    if remaining is not None and remaining > 0:
        m["leads_needed_for_remaining"] = round(remaining / r) if r > 0 else None
        m["covered_by_pipeline_pct"] = round(100 * min(1, (work * r) / remaining)) if remaining else 100
    return m

# ------------------------------------------------------------------ CSV onboarding
def _cols(headers, alias):
    norm = {re.sub(r"[^a-z0-9]", "", h.lower()): i for i, h in enumerate(headers)}
    out = {}
    for k, names in alias.items():
        for n in names:
            if n in norm: out[k] = norm[n]; break
    return out

def _read_csv(text):
    text = (text or "").lstrip("\ufeff")
    if not text.strip(): raise GErr(400, "empty file")
    try: dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error: dialect = csv.excel
    rd = csv.reader(io.StringIO(text), dialect)
    try: headers = [h.strip() for h in next(rd)]
    except StopIteration: raise GErr(400, "empty file")
    return headers, rd

def _money(s):
    s = re.sub(r"[^\d.\-]", "", str(s or ""))
    try: return float(s) if s not in ("", "-", ".") else None
    except ValueError: return None

INV_ALIAS = {"vin": ["vin", "vinnumber"], "stock": ["stock", "stocknumber", "stockno", "stock#", "stk"], "year": ["year", "modelyear", "yr"], "make": ["make"], "model": ["model"], "trim": ["trim", "series"],
             "cond": ["condition", "type", "newused", "newuse", "inventorytype", "vehicletype"], "price": ["price", "internetprice", "sellingprice", "advertisedprice", "askingprice", "webprice", "listprice"],
             "msrp": ["msrp"], "miles": ["mileage", "miles", "odometer"], "date": ["inventorydate", "datein", "dateinstock", "instockdate", "acquired", "acquireddate", "dateadded", "receiveddate", "datereceived"],
             "days": ["daysinstock", "daysoninventory", "age", "daysoflot", "daysonlot", "days"], "color": ["color", "exteriorcolor", "extcolor"], "photo": ["photo", "photourl", "imageurl", "image"], "cost": ["cost", "unitcost", "vehiclecost", "totalcost", "invoice", "invoiceprice"], "url": ["url", "detailurl", "vdp"]}

def import_inventory(ctx, csv_text):
    if ctx.mode != "account": raise GErr(403, "Inventory upload is for your own store. Create your store first (the demo store is read-only).")
    headers, rd = _read_csv(csv_text); c = _cols(headers, INV_ALIAS)
    if "price" not in c or not ({"vin", "stock"} & set(c)) or not ("model" in c):
        raise GErr(422, "Need at least these columns: VIN (or Stock #), Model, and Price. Also useful: Year, Make, Trim, New/Used, MSRP, Mileage, Inventory Date or Days in Stock, Cost, Photo URL.", {"headers_found": headers[:30]})
    units, bad, costs, seen = [], [], {}, set()
    today = datetime.date.today(); ts = now_iso()
    for n, row in enumerate(rd, start=2):
        if len(units) >= 5000: bad.append("row limit (5,000) reached"); break
        if not any(x.strip() for x in row): continue
        g = lambda k: (row[c[k]].strip() if k in c and c[k] < len(row) else "")
        vin = re.sub(r"[^A-Za-z0-9]", "", g("vin")).upper(); stock = g("stock")[:30]
        key = vin or ("STK" + stock.upper())
        if not (vin or stock): bad.append(f"line {n}: no VIN or stock number"); continue
        if key in seen: bad.append(f"line {n}: duplicate {key}"); continue
        price = _money(g("price"))
        if price is not None and not (500 <= price <= 2_000_000): bad.append(f"line {n}: price {price:g} looks wrong; skipped price"); price = None
        try: yr = int(re.sub(r"\D", "", g("year"))[:4]) if g("year") else None
        except ValueError: yr = None
        cond = "new" if re.match(r"(?i)^\s*n", g("cond")) else "used" if g("cond") else ("new" if (yr or 0) >= today.year and (_money(g("miles")) or 0) < 500 else "used")
        idate = None
        if g("date"):
            from ..integrations.vinsolutions.outcomes import parse_dt
            d = parse_dt(g("date")); idate = d.strftime("%Y/%m/%d") if d else None
        if not idate and g("days"):
            dd = _money(g("days"))
            if dd is not None and 0 <= dd <= 3000: idate = (today - datetime.timedelta(days=int(dd))).strftime("%Y/%m/%d")
        name = " ".join(x for x in [str(yr or ""), g("make"), g("model"), g("trim")] if x).strip()
        u = {"vin": key if vin else ("UPLOAD" + hashlib.sha1(key.encode()).hexdigest()[:11].upper()), "stock_number": stock or None, "condition": cond, "certified": False, "year": yr, "make": g("make") or None, "model": g("model") or None,
             "trim": g("trim") or None, "name": name or key, "exterior_color": g("color") or None, "mileage": int(_money(g("miles"))) if _money(g("miles")) is not None else None, "msrp": _money(g("msrp")),
             "advertised_price_with_fees": price, "advertised_headline_price": price, "advertised_headline_label": "Uploaded price", "fees_included": [], "rebates_included": [], "conditional_offers": [], "conditional_total": 0,
             "call_for_price": price is None, "status": "In Stock", "in_transit": False, "days_on_lot": None, "inventory_date": idate, "detail_url": g("url") or None, "photo_url": g("photo") or None,
             "captured_at": ts, "first_seen_at": ts, "last_changed_at": ts, "price_history": [], "fingerprint": hashlib.sha1((key + str(price)).encode()).hexdigest()[:12]}
        seen.add(key); units.append(u)
        cv = _money(g("cost"))
        if cv is not None and cv > 0: costs[u["vin"]] = {"cost": round(cv, 2), "floor": None, "holdback": None, "note": "inventory upload", "updated_at": ts, "updated_by": ctx.actor}
    if not units: raise GErr(422, "No usable rows found.", {"rejected": bad[:20]})
    d = EN.A.TENANTS_DIR if hasattr(EN.A, "TENANTS_DIR") else None
    path = os.path.join(A.TENANTS_DIR, ctx.tid, "inventory.json")
    prev = read_json(path, {}) or {}
    n_new = sum(1 for u in units if u["condition"] == "new")
    doc = {"store": {"name": ctx.cfg["store_name"], "website_url": ctx.cfg.get("website_url"), "platform": "csv upload"}, "captured_at": ts, "status": "ok", "source": "csv_upload",
           "counts": {"total": len(units), "new": n_new, "used": len(units) - n_new, "with_price": sum(1 for u in units if u["advertised_price_with_fees"])}, "changes": {"new": len(units), "changed": 0, "unchanged": 0, "removed": len(prev.get("units", []))},
           "errors": [], "stale": False, "requests_made": 0, "duration_s": 0, "units": units}
    with lock():
        atomic_write(path, doc)
        cfgp = os.path.join(A.TENANTS_DIR, ctx.tid, "config.json"); cfg = read_json(cfgp, {}) or {}; cfg["own_feed"] = "csv"; atomic_write(cfgp, cfg)
        if costs:
            cur = read_json(ctx.scope.p("costs.json"), {}) or {}; cur.update(costs); atomic_write(ctx.scope.p("costs.json"), cur)
    EN.ACT.audit(ctx.scope, ctx.actor, "gm.inventory_upload", "inventory", None, {"units": len(units), "costs": len(costs), "rejected": len(bad)})
    return {"ok": True, "units": len(units), "new": n_new, "used": len(units) - n_new, "with_price": doc["counts"]["with_price"], "costs_imported": len(costs), "rejected": bad[:20], "rejected_count": len(bad),
            "note": "Inventory loaded from your file (tag ACTUAL). Rival prices still come from the rivals' public sites. Nothing was sent or changed on any website."}

LEAD_ALIAS = {"first": ["first", "firstname", "fname"], "last": ["last", "lastname", "lname"], "name": ["name", "customer", "customername", "fullname", "contact"], "email": ["email", "emailaddress"], "phone": ["phone", "phonenumber", "cell", "mobile", "homephone"],
              "source": ["source", "leadsource", "origin", "provider"], "date": ["leaddate", "date", "created", "createddate", "received", "receiveddate", "requestdate", "datecreated"], "year": ["year", "vehicleyear"], "make": ["make", "vehiclemake"],
              "model": ["model", "vehiclemodel"], "trim": ["trim"], "vehicle": ["vehicle", "vehicleofinterest", "interest", "unit"], "stock": ["stock", "stocknumber"], "vin": ["vin"], "comments": ["comments", "comment", "notes", "message", "customercomments"],
              "first_response": ["firstresponse", "firstresponseat", "firstcontact", "firstcontactdate", "responsedate", "firstresponsetime"]}

def import_leads(ctx, csv_text):
    if ctx.mode != "account": raise GErr(403, "Lead upload is for your own store. Create your store first (the demo store is read-only).")
    from ..integrations.vinsolutions import store as vs, adf
    from ..integrations.vinsolutions.outcomes import parse_dt
    headers, rd = _read_csv(csv_text); c = _cols(headers, LEAD_ALIAS)
    if "date" not in c or not ({"email", "phone", "name", "last"} & set(c)):
        raise GErr(422, "Need a lead date column plus a customer identifier (Email, Phone, or Name). Optional: Source, Vehicle (or Year/Make/Model), First Response time, Comments.", {"headers_found": headers[:30]})
    created = dup = 0; bad = []; fr_n = 0
    for n, row in enumerate(rd, start=2):
        if created + dup >= 5000: bad.append("row limit (5,000) reached"); break
        if not any(x.strip() for x in row): continue
        g = lambda k: (row[c[k]].strip() if k in c and c[k] < len(row) else "")
        d = parse_dt(g("date"))
        if not d: bad.append(f"line {n}: no usable date"); continue
        first, last = g("first"), g("last")
        if not (first or last) and g("name"):
            nm = g("name")
            if "," in nm: last, first = [x.strip() for x in nm.split(",", 1)]; first = first.split()[0] if first.split() else ""
            else: b = nm.split(); first, last = (b[0], " ".join(b[1:])) if len(b) > 1 else (nm, "")
        em = (re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", g("email")) or [""])[0].lower(); ph = adf.norm_phone(g("phone"))
        if not (em or ph or (first and last)): bad.append(f"line {n}: no way to identify the customer"); continue
        veh = {"year": g("year"), "make": g("make"), "model": g("model"), "trim": g("trim"), "stock": g("stock"), "vin": g("vin").upper(), "condition": "", "interest": "buy", "price": "", "price_type": "", "comments": ""}
        if not (veh["make"] or veh["model"]) and g("vehicle"):
            parts = g("vehicle").split(); 
            if parts and parts[0].isdigit() and len(parts[0]) == 4: veh["year"] = parts.pop(0)
            if parts: veh["make"] = parts.pop(0)
            if parts: veh["model"] = " ".join(parts)
        lead = {"first": first[:80], "last": last[:80], "email": em, "phone": g("phone")[:30], "phone10": ph, "vehicle": veh, "source": (g("source") or "CSV import")[:80], "request_date": d.isoformat(), "comments": g("comments")[:500]}
        rec, ok = vs.add_lead(tid=ctx.tid, lead=lead, received_at=d.replace(microsecond=0).isoformat())
        if ok: created += 1
        else: dup += 1; continue
        fr = parse_dt(g("first_response"))
        if fr:
            vs.add_activity(ctx.tid, {"kind": "first_response_import", "lead_id": rec["id"], "at": fr.replace(microsecond=0).isoformat(), "delivery": "imported", "source": "csv_upload", "summary": "First response time from your lead file"}); fr_n += 1
    EN.ACT.audit(ctx.scope, ctx.actor, "gm.leads_upload", "leads", None, {"created": created, "dup": dup, "rejected": len(bad)})
    return {"ok": True, "created": created, "duplicates": dup, "first_responses": fr_n, "rejected": bad[:20], "rejected_count": len(bad),
            "note": "Leads loaded from your file (tag ACTUAL). Nothing was sent to any customer." + ("" if fr_n else " Your file has no first-response times, so response speed will show as unknown, never guessed.")}

# ------------------------------------------------------------------ go-live checklist
MANUAL = [("approvers", "Name the approvers", "Who approves price changes and customer messages (a GM plus a backup). Every send and every price change needs a named human."),
          ("send_window", "Confirm store hours and send window", "Messages only leave inside the window you set (default 9 a.m.–8 p.m. local)."),
          ("lead_forward", "Ask your lead providers to add Dealer Bot as an extra recipient", "Needs the inbound email domain set up first. Until then no inbound address exists and no lead email is received. CSV upload works meanwhile."),
          ("email_domain", "Send DNS records for the sending domain (SPF / DKIM / DMARC)", "Required before any email can leave. Email stays OFF until this is confirmed."),
          ("sms_reg", "Start text-message registration (10DLC)", "SMS stays OFF until carrier registration is approved and consent is confirmed."),
          ("baseline", "Export your prior 60–90 day baseline", "Leads, first-response time, appointments, shows, sold and gross by source. Results are compared with your own baseline, never industry benchmarks."),
          ("gonogo", "Write the go/no-go rule on Day 1", "Thresholds in writing, before any pilot data exists.")]

def golive(ctx):
    st = read_json(ctx.scope.p("golive.json"), {}) or {}
    tdir = os.path.join(A.TENANTS_DIR, ctx.tid)
    inv = read_json(os.path.join(tdir, "inventory.json"), {}) or {}; ustatus = read_json(os.path.join(tdir, "status.json"), {}) or {}
    n_units = len(inv.get("units") or []); comps = ctx.cfg.get("competitors") or []
    comp_units = sum(len((read_json(os.path.join(tdir, "competitors", c["id"] + ".json"), {}) or {}).get("units") or []) for c in comps)
    costs = read_json(ctx.scope.p("costs.json"), {}) or {}
    try:
        from ..integrations.vinsolutions import store as vs
        n_leads = len([l for l in vs.leads(ctx.tid) if not l.get("test")]); n_sold = len(vs.outcomes(ctx.tid)["rows"])
    except Exception:
        n_leads = n_sold = 0
    t = get_targets(ctx); asm = EN.assumptions(ctx)
    demo = ctx.demo; acct = ctx.mode == "account"
    def item(k, title, how, done, detail, manual=False, blocked=None):
        return {"key": k, "title": title, "how": how, "done": bool(done), "detail": detail, "manual": manual, "blocked": blocked}
    auto = [item("account", "Create your store", "Store name, website, and rivals.", acct, "Your store exists and you are signed in." if acct else ("Demo store: create your own to go live." if demo else "Not signed in.")),
            item("inventory", "Load your inventory", "Read from your public site, or upload a CSV.", n_units > 0 and not demo, f"{n_units} units loaded ({inv.get('source') or (inv.get('store') or {}).get('platform') or 'public site'})" if n_units else "No inventory yet: upload a CSV or wait for the site read."),
            item("rivals", "Rival stores read", "Same-brand rivals whose public prices are compared.", comp_units > 0 and not demo, f"{len(comps)} rival(s), {comp_units} units read" if comps else "No rivals added yet."),
            item("costs", "Enter unit costs", "From an upload or per unit. Cost is never guessed; without it margin checks say 'needs cost'.", len(costs) > 0 and not demo, f"{len(costs)} units have a dealer-entered cost" if costs else "None entered yet."),
            item("leads", "Load your leads", "CSV upload now; live feed once inbound is set up.", n_leads > 0 and not demo, f"{n_leads} leads loaded" if n_leads else "None yet."),
            item("sold", "Import your sold log", "CRM Sold Log CSV (Money view): sales, gross and outcomes.", n_sold > 0 and not demo, f"{n_sold} rows imported" if n_sold else "Not imported yet."),
            item("targets", "Set monthly targets", "Units and gross, in your own words.", t.get("units") is not None and t.get("gross") is not None, f"{t.get('units'):g} units, ${t.get('gross'):,.0f} gross (USER INPUT)" if (t.get("units") is not None and t.get("gross") is not None) else "Not set."),
            item("assumptions", "Enter your average gross and lead-to-sale rate", "Lets leads be valued. Nothing is assumed for you.", asm["avg_front_gross"]["tag"] == "USER INPUT" and asm["lead_close_rate_pct"]["tag"] == "USER INPUT", "Set (USER INPUT)." if asm["avg_front_gross"]["tag"] == "USER INPUT" else "Not set (Profit calculator → Use my numbers).")]
    man = [item(k, title, how, bool(st.get(k)), (st.get(k) or {}).get("at", "")[:10] if isinstance(st.get(k), dict) else "", manual=True) for k, title, how in MANUAL]
    for m in man: m["done_by"] = (st.get(m["key"]) or {}).get("by") if isinstance(st.get(m["key"]), dict) else None
    items = auto + man
    return {"items": items, "done": sum(1 for i in items if i["done"]), "total": len(items), "demo": demo, "outbound": {"email": "OFF", "sms": "OFF", "note": "Email and SMS are OFF. Nothing is sent without a named manager approving it."},
            "sync": {"status": ustatus.get("status"), "finished": ustatus.get("last_run_finished")}, "generated_at": now_iso()}

def golive_set(ctx, b):
    if ctx.role not in ("gm", "gsm"): raise PermissionError("Only the GM or GSM can update the checklist")
    k = str(b.get("key") or "")
    if k not in {m[0] for m in MANUAL}: raise GErr(400, "unknown checklist item")
    st = read_json(ctx.scope.p("golive.json"), {}) or {}
    if b.get("done"): st[k] = {"at": now_iso(), "by": ctx.actor}
    else: st.pop(k, None)
    with lock(): atomic_write(ctx.scope.p("golive.json"), st)
    return golive(ctx)

def onboarding_status(ctx):
    g = golive(ctx)
    return {"mode": ctx.mode, "demo": ctx.demo, "store": ctx.cfg.get("store_name"), "checklist_done": g["done"], "checklist_total": g["total"], "items": {i["key"]: i["done"] for i in g["items"]}, "sync": g["sync"]}
