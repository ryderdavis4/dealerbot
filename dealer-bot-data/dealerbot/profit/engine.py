"""Profit Engine core. Turns real data (pricing analysis, rival price events, leads, inventory age, dealer-entered inputs) into ranked
OPPORTUNITIES with a documented formula, an owner (role) and a deadline. Decisions (approve / assign / modify / reject / snooze / start /
wait / complete / note) are recorded with who/when; results are recorded as entered by the dealer (USER INPUT) or measured from data.
Rules: no invented numbers (a value that cannot be computed is None + 'needs input'); estimates are never called results; nothing is sent."""
import os, json, re, hashlib, datetime, secrets, math
from ..pricing import analysis as A, settings as S, actions as ACT, events as EV, leads_src
from ..pricing.store import read_json, atomic_write, append_jsonl, read_jsonl, now_iso, lock
from . import roles as R, make_demo, demo_dept, agents as AG

DEMO_ID = make_demo.DEMO_ID
TAGS = ("ACTUAL", "DEMO", "USER INPUT", "ESTIMATED", "MEASURED", "FORECAST")
STATUSES = ("New", "Assigned", "In progress", "Waiting", "Completed", "Rejected", "Expired", "Snoozed")
DEMO_ASSUMP = {"avg_front_gross": 1850, "lead_close_rate_pct": 8, "holding_cost_per_day": 38}
ASSUMP_SPEC = {
    "avg_front_gross": ("Average front gross per unit ($)", 0, 50000, "Used to value leads. Enter the store's own average; nothing is assumed for you."),
    "lead_close_rate_pct": ("Lead-to-sale rate (%)", 0, 100, "Share of internet leads that buy. Use your CRM's own number."),
    "holding_cost_per_day": ("Holding cost per unit per day ($)", 0, 1000, "Floorplan interest + insurance + depreciation you assign per day on a unit."),
}
DEMO_COMMENTS = ["What's your best out-the-door price on this one?", "Is it still available? Can I test drive Saturday?", "Does the advertised price include fees? I can buy this week.", "Do you take trades? What would you give me for mine?",
                 "Looking for the lowest monthly payment you can do.", "Interested, please send more photos.", "Another dealer has this cheaper. Can you beat it?", "Is it still available?"]
DEPT_LABEL = {"sales": "Sales", "leads": "Leads", "inventory": "Inventory", "pricing": "Pricing", "service": "Service", "fi": "F&I", "retention": "Retention", "profit": "Profit"}
NEEDS = {"service": "Service drive data (repair orders, declined work, appointments) from your DMS/scheduler",
         "fi": "F&I deal data (products sold per deal, penetration, PVR) from your DMS or F&I menu export",
         "retention": "Customer/sales history (past buyers, trade & lease-end dates) from your DMS/CRM",
         "sales": "Sold / lost / appointment outcomes (CRM Sold Log CSV) on the Attribution page"}
OWNER_LABEL = lambda o: R.label(o)

def _pf(x):
    try: return float(x)
    except (TypeError, ValueError): return None
def money(n):
    return "needs input" if n is None else ("-" if n < 0 else "") + "${:,.0f}".format(abs(n))
def oid(*parts):
    return "o_" + hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:12]
def parse_dt(s):
    try:
        d = datetime.datetime.fromisoformat(str(s))
        return d if d.tzinfo else d.astimezone()
    except (TypeError, ValueError):
        return None
def iso(d): return d.replace(microsecond=0).isoformat()

class Ctx:
    """tenant + scope + who is asking"""
    def __init__(self, tid, cfg, scope, actor, role, mode):
        self.tid, self.cfg, self.scope, self.actor, self.role, self.mode = tid, cfg, scope, actor, R.norm(role), mode
        self.demo = bool(cfg.get("demo"))

# ------------------------------------------------------------------ state files
def _dec(ctx): return read_json(ctx.scope.p("profit_decisions.json"), {}) or {}
def _save_dec(ctx, d): atomic_write(ctx.scope.p("profit_decisions.json"), d)
def _hist(ctx): return read_jsonl(ctx.scope.p("profit_history.jsonl"))
def log_event(ctx, opp, action, detail=None):
    e = {"at": now_iso(), "actor": ctx.actor, "role": ctx.role, "opp": opp.get("id"), "dept": opp.get("dept"), "type": opp.get("type"), "title": opp.get("title"),
         "action": action, "detail": detail or {}}
    append_jsonl(ctx.scope.p("profit_history.jsonl"), e)
    ACT.audit(ctx.scope, ctx.actor, "engine." + action, "opportunity", opp.get("id"), {"type": opp.get("type"), **(detail or {})})
    return e

def assumptions(ctx):
    saved = read_json(ctx.scope.p("profit_assumptions.json"), {}) or {}
    out = {}
    for k, (label, lo, hi, hlp) in ASSUMP_SPEC.items():
        v = saved.get(k)
        if v is not None:
            out[k] = {"value": v, "tag": "USER INPUT", "label": label, "help": hlp, "min": lo, "max": hi}
        elif ctx.demo:
            out[k] = {"value": DEMO_ASSUMP[k], "tag": "DEMO", "label": label, "help": hlp, "min": lo, "max": hi}
        else:
            out[k] = {"value": None, "tag": None, "label": label, "help": hlp, "min": lo, "max": hi}
    return out

def set_assumptions(ctx, body):
    clean, errs = {}, []
    for k, v in (body or {}).items():
        if k not in ASSUMP_SPEC: errs.append(f"unknown: {k}"); continue
        if v in (None, ""): clean[k] = None; continue
        x = _pf(v); lo, hi = ASSUMP_SPEC[k][1], ASSUMP_SPEC[k][2]
        if x is None or x != x or x < lo or x > hi: errs.append(f"{k}: must be between {lo} and {hi}"); continue
        clean[k] = x
    if errs: return None, errs
    cur = read_json(ctx.scope.p("profit_assumptions.json"), {}) or {}
    cur.update(clean); atomic_write(ctx.scope.p("profit_assumptions.json"), {k: v for k, v in cur.items() if v is not None})
    ACT.audit(ctx.scope, ctx.actor, "engine.assumptions", "assumptions", None, clean)
    return assumptions(ctx), []

# ------------------------------------------------------------------ data gathering
def _costs(ctx):
    c = dict(read_json(ctx.scope.p("costs.json"), {}) or {})
    return c

def _analysis(ctx):
    costs = _costs(ctx)
    demo_costs = set()
    if ctx.demo:
        inv = (read_json(os.path.join(A.TENANTS_DIR, ctx.tid, "inventory.json"), {}) or {}).get("units", [])
        for u in inv:
            if u["vin"] not in costs and u.get("advertised_price_with_fees"):
                costs[u["vin"]] = {"cost": round(u["advertised_price_with_fees"] * (0.925 + (int(u["vin"][-2:], 16) % 9) / 200)), "floor": None, "holdback": None, "note": "DEMO cost", "demo": True}
                demo_costs.add(u["vin"])
    st = read_json(ctx.scope.p("settings.json"), {}) or {}
    a = A.analyze(ctx.tid, st, costs)
    return a, demo_costs

def _leads(ctx):
    """Unified lead list with response facts. Sources: platform DB (read-only), VinSolutions inbound store, demo example. Returns (leads, source_label, connected)."""
    now = datetime.datetime.now().astimezone()
    out = []
    if ctx.demo:
        from ..integrations.vinsolutions import example
        d = example.build(now)
        acts = {}
        for a in d["activity"]: acts.setdefault(a.get("lead_id"), []).append(a)
        rows = d["outcomes"]["rows"]
        for l in d["leads"]:
            out.append(_lead_row(l, acts.get(l["id"], []), rows, now, "DEMO"))
        for i, l in enumerate(out):   # simulated customer messages so the Customer Psychology specialist has something to read (DEMO)
            l["comment"] = DEMO_COMMENTS[i % len(DEMO_COMMENTS)]
        return out, "Simulated example leads (fictional people)", True
    src = []
    try:
        from ..integrations.vinsolutions import store as vs, outcomes as oc
        L = [l for l in vs.leads(ctx.tid) if not l.get("test")]
        acts = {}
        for a in vs.activity(ctx.tid): acts.setdefault(a.get("lead_id"), []).append(a)
        rows = vs.outcomes(ctx.tid)["rows"]
        for l in L: out.append(_lead_row(l, acts.get(l["id"], []), rows, now, "ACTUAL"))
        if L: src.append("CRM inbound (ADF/webhook)")
    except Exception:
        pass
    try:
        import sqlite3
        c = leads_src._conn()
        if c and leads_src.available(ctx.tid):
            for r in c.execute("SELECT id,created_at,source,first,last,email,vehicle,status,first_response_at,stopped FROM leads WHERE tenant_id=? AND is_test=0 ORDER BY created_at DESC LIMIT 800", (ctx.tid,)):
                try: v = json.loads(r["vehicle"] or "{}")
                except ValueError: v = {}
                recv = datetime.datetime.fromtimestamp(r["created_at"]).astimezone()
                fr = datetime.datetime.fromtimestamp(r["first_response_at"]).astimezone() if r["first_response_at"] else None
                out.append({"id": r["id"], "name": f"{r['first']} {r['last']}".strip() or "(no name)", "source": r["source"], "vehicle": " ".join(str(v.get(k) or "") for k in ("year", "make", "model", "trim")).strip() or "Vehicle not specified",
                            "received_at": iso(recv), "first_response_at": iso(fr) if fr else None, "appt": r["status"] == "appointment", "outcome": "sold" if r["status"] == "sold" else ("lost" if (r["status"] in ("stopped",) or r["stopped"]) else None),
                            "last_touch": iso(fr) if fr else None, "tag": "ACTUAL"})
            src.append("Dealer Bot inbox")
        if c: c.close()
    except Exception:
        pass
    return out, " + ".join(src) if src else None, bool(out)

def _lead_row(l, acts, outcome_rows, now, tag):
    from ..integrations.vinsolutions import outcomes as oc
    v = l.get("vehicle") or {}
    name = f"{l.get('first','')} {l.get('last','')}".strip() or "(no name)"
    ev = sorted([a for a in acts if a.get("kind") in ("reply_sent", "first_response_import") and a.get("delivery") in ("sent", "imported")], key=lambda a: a["at"])
    fr = ev[0]["at"] if ev else None
    touches = sorted(a["at"] for a in acts if a.get("delivery") in ("sent", "imported") and a.get("kind") in ("reply_sent", "followup_sent", "first_response_import"))
    appt = any(a.get("kind") == "appointment_set" for a in acts)
    outcome = None
    try:
        for r in outcome_rows:
            if r["status"] in ("sold", "lost"):
                lead, _ = oc.match_lead(r, [l])
                if lead: outcome = r["status"]
    except Exception:
        pass
    return {"id": l["id"], "name": name, "source": l.get("source"), "vehicle": " ".join(x for x in [v.get("year"), v.get("make"), v.get("model"), v.get("trim")] if x) or "Vehicle not specified",
            "received_at": l["received_at"], "first_response_at": fr, "appt": appt, "outcome": outcome, "last_touch": touches[-1] if touches else None, "tag": tag,
            "comment": None if l.get("simulated") else (str(l.get("comments") or "")[:300] or None)}

def _lead_states(leads, missed_after=30):
    now = datetime.datetime.now().astimezone()
    res = {"hot": [], "at_risk": [], "follow_up": [], "reactivation": []}
    rts = []
    for l in leads:
        recv = parse_dt(l["received_at"]); 
        if not recv or l.get("outcome"): continue
        age_min = (now - recv).total_seconds() / 60
        l["age_min"] = round(age_min)
        if l["first_response_at"]:
            fr = parse_dt(l["first_response_at"])
            if fr and fr >= recv: rts.append((fr - recv).total_seconds())
        if not l["first_response_at"]:
            if age_min <= missed_after: res["hot"].append(l)
            elif age_min <= 60 * 24 * 10: res["at_risk"].append(l)
            elif age_min <= 60 * 24 * 90: res["reactivation"].append(l)
        elif not l["appt"]:
            lt = parse_dt(l["last_touch"]) or recv
            since = (now - lt).total_seconds() / 3600
            if age_min > 60 * 24 * 14 and age_min <= 60 * 24 * 90: res["reactivation"].append(l)
            elif since >= 24 and age_min <= 60 * 24 * 14: res["follow_up"].append(l)
    for k in res: res[k].sort(key=lambda l: l["age_min"] if k in ("hot",) else -l["age_min"] if k != "follow_up" else l["age_min"])
    med = sorted(rts)[len(rts) // 2] if rts else None
    return res, med, len(rts)

# ------------------------------------------------------------------ opportunity builders
def _inp(label, value, tag, note=None):
    return {"label": label, "value": value, "tag": tag, "note": note}

def classify_unit(r, st):
    """Inventory classification with the WHY. days = days since the dealer site's published inventory date."""
    d = r["days"]; pos = r["position"]
    if d is None: return None
    if d >= 120:
        return ("LIQUIDATE", "MANAGER REVIEW", f"In inventory {d} days (≥ 120). Long-aged units need a manager decision (price, wholesale, or event). Dealer Bot never acts on this by itself.")
    if d >= 60 and pos == "higher":
        return ("ACCELERATE", None, f"In inventory {d} days (≥ 60) and a rival lists the same unit cheaper (you are {money(abs(r['gap']))} higher). Moving to market should speed the turn.")
    if d >= 60:
        why = {"at_market": "already priced at market", "lower": "priced below the rival", "no_comp": "no comparable rival unit was found", "no_price": "no published price"}.get(pos, "no rival pressure detected")
        return ("MARKET", None, f"In inventory {d} days (≥ 60) but {why}. The lever is exposure (photos, ads, lead follow-up), not price.")
    if pos == "lower" and r["rec"]["action"] == "raise":
        return ("PROTECT GROSS", None, f"Only {d} days old and you are {money(r['gap'])} below the rival. Hold or raise to protect gross.")
    return None

def _ev_exact(r, c):
    """Evidence from the rival car that decides the gap (exact window-sticker match only): its stock number, VIN and sticker flags."""
    dc = next((x for x in r.get("comps") or [] if x.get("cid") == c.get("cid") and x.get("state") == "compared"), None) or {}
    ref = dc.get("ref") or {}
    return {"rival": c["name"], "rival_price": c["price"], "gap": r["gap"], "rival_stock": ref.get("stock"), "rival_vin": ref.get("vin"),
            "sticker_match": (dc.get("sticker") or {}).get("status") == "exact", "flags": [f["text"] for f in (dc.get("flags") or [])][:4]}

def build_opps(ctx):
    a, demo_costs = _analysis(ctx)
    st = a["settings"]; asm = assumptions(ctx)
    now = datetime.datetime.now().astimezone()
    rows = a["rows"]
    opps = []
    conn = {"pricing": True, "inventory": True, "leads": False, "sales": False, "service": False, "fi": False, "retention": False}
    src_note = {}
    def cost_tag(r): return "DEMO" if r["vin"] in demo_costs else "USER INPUT"
    hc = asm["holding_cost_per_day"]; afg = asm["avg_front_gross"]; lcr = asm["lead_close_rate_pct"]

    # ---------------- Pricing: rival price gaps (per unit)
    risk = [r for r in rows if r["position"] == "higher" and r["opp"] and r["opp"]["kind"] == "at_risk" and r["rec"]["action"] in ("match", "split", "review") and r["confidence"] in ("high", "medium")]
    risk.sort(key=lambda r: (0 if r["confidence"] == "high" else 1, -r["opp"]["dollars"]))
    for r in risk[:14]:
        rec, c = r["rec"], r["cheapest"]; m = rec.get("margin") or {}
        gross_now = r["cost"]["gross_now"]; value = None; formula = None; inputs = []
        if gross_now is not None:
            value = max(0, gross_now)
            formula = "Front gross on this unit if it sells at today's price = advertised price − (entered cost − holdback). Shown as EXPOSED gross (what is at risk if the shopper buys the rival's unit instead). Not a forecast."
            inputs = [_inp("Your advertised price", r["price"], "ACTUAL", f"read {short(r['captured_at'])}"), _inp("Unit cost (dealer-entered)", r["cost"]["eff_cost"], cost_tag(r))]
        elif afg["value"] is not None:
            value = afg["value"]; formula = "Average front gross per unit (dealer-entered) — used because this unit has no entered cost. Exposure if the unit is lost to the rival."
            inputs = [_inp("Average front gross per unit", afg["value"], afg["tag"])]
        else:
            formula = "Needs input: enter this unit's cost (Costs & rules) or the store's average front gross (Assumptions)."
        inputs += [_inp("Rival advertised price", c["price"], "ACTUAL", f"{c['name']}, read {short(r['comps'][0].get('captured_at') if r['comps'] else None)}"), _inp("Gap (rival − you)", r["gap"], "ACTUAL")]
        after = f" Gross after the move: {money(m['gross_after'])} ({m['basis']})." if m.get("gross_after") is not None else " Margin check needs a unit cost."
        opps.append(dict(id=oid("price", r["vin"]), dept="pricing", type="price_gap", cond=r["cond"], unit={"vin": r["vin"], "stock": r["stock"], "name": r["name"], "price": r["price"], "days": r["days"], "photo": r["photo"], "cond": r["cond"]},
            title=f"{c['name']} is {money(abs(r['gap']))} cheaper: {r['name']}",
            what=f"{c['name']} advertises {r['name']} at {money(c['price'])}; you advertise {money(r['price'])} ({money(abs(r['gap']))} higher). Match confidence: {r['confidence']}.",
            why="A shopper comparing the two listings sees you as the more expensive option; the advertised-price gap is the first thing they compare.",
            recommendation=f"{ACT_LABEL.get(rec['action'], rec['action']).capitalize()}: set the advertised price to {money(rec['target'])} (change {money(rec['change'])}).{after}", target=rec["target"],
            value=value, value_tag="ESTIMATED" if value is not None else None, formula=formula, inputs=inputs, needs=None if value is not None else "unit cost or average front gross",
            urgency=.75 if (r["days"] or 0) < 90 else .9, confidence={"high": .8, "medium": .55}.get(r["confidence"], .4), timef=min(1, (r["days"] or 30) / 120), intent=.6,
            owner="used_mgr" if r["cond"] == "used" else "gsm", days=1, evidence=_ev_exact(r, c)))
    # ---------------- Pricing: room to raise
    room = [r for r in rows if r["position"] == "lower" and r["rec"]["action"] == "raise" and r["confidence"] in ("high", "medium")]
    room.sort(key=lambda r: -r["rec"]["change"])
    for r in room[:6]:
        rec, c = r["rec"], r["cheapest"]
        opps.append(dict(id=oid("raise", r["vin"]), dept="pricing", type="price_room", cond=r["cond"], unit={"vin": r["vin"], "stock": r["stock"], "name": r["name"], "price": r["price"], "days": r["days"], "photo": r["photo"], "cond": r["cond"]},
            title=f"Room to raise {money(rec['change'])}: {r['name']}",
            what=f"{c['name']} advertises the same unit {money(r['opp']['dollars'])} higher ({money(c['price'])} vs your {money(r['price'])}).", why="You are priced below the market on a unit that is not aged; the difference is margin you may be giving away.",
            recommendation=f"Raise the advertised price to {money(rec['target'])}, staying {money(c['price'] - rec['target'])} under the rival.", target=rec["target"],
            value=rec["change"], value_tag="ESTIMATED", formula="Extra front gross if the unit sells at the raised price = suggested price − current advertised price (the rival's own price is the evidence). Only realized if it sells.",
            inputs=[_inp("Your advertised price", r["price"], "ACTUAL"), _inp("Suggested price", rec["target"], "ESTIMATED", f"{st['raise_share_pct']:g}% of the room"), _inp("Rival advertised price", c["price"], "ACTUAL")],
            urgency=.35, confidence={"high": .75, "medium": .5}.get(r["confidence"], .4), timef=.2, intent=.4, owner="used_mgr" if r["cond"] == "used" else "gsm", days=3,
            evidence=_ev_exact(r, c)))
    # ---------------- Inventory: aging classification
    cls_counts = {}
    aged = []
    for r in rows:
        k = classify_unit(r, st)
        if k:
            cls_counts[k[0]] = cls_counts.get(k[0], 0) + 1
            r["_cls"] = k
            if k[0] in ("LIQUIDATE", "ACCELERATE", "MARKET"): aged.append(r)
    aged.sort(key=lambda r: -(r["days"] or 0))
    seen_price = {o["unit"]["vin"] for o in opps if o["dept"] == "pricing" and o["type"] == "price_gap"}
    for r in [x for x in aged if x["vin"] not in seen_price][:10]:
        k = r["_cls"]; d = r["days"]
        over = max(0, d - st["aged_days"]); value = None; formula = "Needs input: enter a holding cost per day (Assumptions)."; inputs = [_inp("Days in inventory", d, "ACTUAL", "from the dealer site's published inventory date")]
        if hc["value"] is not None:
            value = round(hc["value"] * max(d - 60, 0))
            formula = f"Holding cost already carried beyond 60 days = ${hc['value']:,.0f}/day × {max(d - 60, 0)} days over 60. This is cost already incurred, not future profit."
            inputs.append(_inp("Holding cost per day", hc["value"], hc["tag"]))
        cost_line = f" Gross now: {money(r['cost']['gross_now'])} ({'demo cost' if r['vin'] in demo_costs else 'from your entered cost'})." if r["cost"]["gross_now"] is not None else ""
        opps.append(dict(id=oid("age", r["vin"]), dept="inventory", type="aged_" + k[0].lower().replace(" ", "_"), cond=r["cond"], cls=k[0], cls_flag=k[1],
            unit={"vin": r["vin"], "stock": r["stock"], "name": r["name"], "price": r["price"], "days": d, "photo": r["photo"], "cond": r["cond"]},
            title=f"{k[0]}{' — ' + k[1] if k[1] else ''}: {r['name']} ({d} days)", what=f"{r['name']} (stock {r['stock']}) has been listed {d} days.{cost_line}", why=k[2],
            recommendation={"LIQUIDATE": "Manager review: decide price cut, wholesale, or a dedicated event. Nothing is changed automatically.", "ACCELERATE": f"Move price toward market ({money(r['rec']['target'])} suggested) and feature the unit.", "MARKET": "Refresh photos/description, feature in ads, and ask BDC to surface it to open leads."}[k[0]],
            target=r["rec"]["target"] if k[0] == "ACCELERATE" else None,
            value=value, value_tag="ESTIMATED" if value is not None else None, formula=formula, inputs=inputs, needs=None if value is not None else "holding cost per day",
            urgency=min(1, .5 + over / 200), confidence=.6, timef=min(1, d / 180), intent=.3, owner="used_mgr" if r["cond"] == "used" else "gsm", days=2,
            evidence={"days": d, "position": r["position"], "classification": k[0]}))
    # ---------------- Leads
    leads, lead_src, lead_conn = _leads(ctx)
    conn["leads"] = lead_conn
    states, med_rt, n_rt = _lead_states(leads)
    per_state = {"hot": ("HOT", "lead_hot", .95, .6, "internet_mgr", 0), "at_risk": ("AT RISK", "lead_at_risk", .85, .35, "internet_mgr", 0), "follow_up": ("FOLLOW-UP", "lead_follow_up", .55, .4, "sales_mgr", 1)}
    for key, (lab, typ, urg, conf, owner, dd) in per_state.items():
        for l in states[key][:5]:
            value, formula, inputs = None, "Needs input: enter your average front gross and lead-to-sale rate (Assumptions).", []
            if afg["value"] is not None and lcr["value"] is not None:
                value = round(afg["value"] * lcr["value"] / 100)
                formula = f"Expected gross per lead = average front gross × lead-to-sale rate = ${afg['value']:,.0f} × {lcr['value']:g}%. A store-average expectation, not a prediction for this person."
                inputs = [_inp("Average front gross", afg["value"], afg["tag"]), _inp("Lead-to-sale rate", f"{lcr['value']:g}%", lcr["tag"])]
            age = l["age_min"]; agetxt = f"{age} min" if age < 120 else f"{age // 60} h" if age < 2880 else f"{age // 1440} days"
            what = {"hot": f"New lead {agetxt} ago with no reply yet.", "at_risk": f"No reply has gone out to this lead in {agetxt}.", "follow_up": f"Answered, but no appointment or reply activity for 24+ hours (lead is {agetxt} old)."}[key]
            opps.append(dict(id=oid("lead", l["id"], key), dept="leads", type=typ, cond=None, lead={"id": l["id"], "name": l["name"], "source": l["source"], "vehicle": l["vehicle"], "age_min": age, "state": lab, "tag": l["tag"]},
                title=f"{lab}: {l['name']} · {l['vehicle']}", what=what + f" Source: {l['source']}.",
                why={"hot": "Speed to first reply is the largest controllable factor in whether a shopper books.", "at_risk": "The longer a lead waits, the likelier the shopper has already been answered by another store.", "follow_up": "Most sales need several touches; this lead has gone quiet."}[key],
                recommendation={"hot": "Send the drafted reply now (manager approval required) and call if a phone is on file.", "at_risk": "Reply today with a personal message and offer two appointment times.", "follow_up": "Send a Day-1/3/7 follow-up draft and try a phone call."}[key],
                value=value, value_tag="ESTIMATED" if value is not None else None, formula=formula, inputs=inputs, needs=None if value is not None else "average front gross and lead-to-sale rate",
                urgency=urg, confidence=conf, timef=.9 if key != "follow_up" else .4, intent={"hot": 1, "at_risk": .7, "follow_up": .5}[key], owner=owner, days=dd, evidence={"received_at": l["received_at"]}))
    n_re = len(states["reactivation"])
    if n_re:
        value, formula, inputs = None, "Needs input: enter your average front gross and lead-to-sale rate (Assumptions).", []
        if afg["value"] is not None and lcr["value"] is not None:
            rr = lcr["value"] / 4
            value = round(n_re * afg["value"] * rr / 100)
            formula = f"Stale leads × average front gross × (lead-to-sale rate ÷ 4) = {n_re} × ${afg['value']:,.0f} × {rr:g}%. The ÷4 is a deliberately conservative reactivation assumption (Dealer Bot default, editable in code) since old leads convert far below fresh ones."
            inputs = [_inp("Stale leads (14–90 days, no outcome)", n_re, l0(leads)), _inp("Average front gross", afg["value"], afg["tag"]), _inp("Lead-to-sale rate", f"{lcr['value']:g}%", lcr["tag"])]
        opps.append(dict(id=oid("react", ctx.tid, "group"), dept="leads", type="lead_reactivation", cond=None, group={"count": n_re, "names": [l["name"] for l in states["reactivation"][:8]]},
            title=f"REACTIVATION: {n_re} older leads never closed", what=f"{n_re} leads between 14 and 90 days old have no recorded sale, loss or appointment.", why="Past shoppers who never bought are the cheapest audience: they already raised their hand.",
            recommendation="Approve a reactivation list for the BDC: a short personal message (drafted, manager-approved) mentioning any price changes on the unit they asked about.",
            value=value, value_tag="ESTIMATED" if value is not None else None, formula=formula, inputs=inputs, needs=None if value is not None else "average front gross and lead-to-sale rate",
            urgency=.3, confidence=.3, timef=.2, intent=.3, owner="internet_mgr", days=3, evidence={}))
    # ---------------- Demo-only departments
    if ctx.demo:
        for d in demo_dept.opportunities({}):
            conn[d["dept"]] = True
            inputs = [_inp(l_, v, t_) for l_, v, t_ in d["inputs"]]
            opps.append(dict(id=oid("demo", d["type"]), dept=d["dept"], type=d["type"], cond=None, title=d["title"], what=d["what"], why=d["why"], recommendation=d["action"], value=d["value"], value_tag="DEMO",
                formula=d["formula"], inputs=inputs, needs=None, urgency=d["urgency"], confidence=d["confidence"], timef=.4, intent=.4, owner=d["owner"], days=d["days"], evidence={}, demo=True, overlap=bool(d.get("overlap"))))
        conn["sales"] = True
    # ---------------- Specialist agents: findings that do not come from the sections above
    _agent_opps(ctx, opps, rows, leads, asm, ctx.demo, conn)
    # outcomes imported? sales connected
    try:
        from ..integrations.vinsolutions import store as vs
        if not ctx.demo and vs.outcomes(ctx.tid)["rows"]: conn["sales"] = True
    except Exception:
        pass
    rowmap = {r["vin"]: r for r in rows}
    for o in opps:
        u = o.get("unit")
        if u and u.get("vin") in rowmap:
            r = rowmap[u["vin"]]
            u.update(cost=r["cost"]["eff_cost"], cost_tag=(cost_tag(r) if r["cost"]["eff_cost"] is not None else None), cost_assumed=bool(r["cost"]["assumed"]), gross_now=r["cost"]["gross_now"], msrp=r["msrp"],
                     rival=(r["cheapest"] or {}).get("name"), rival_price=(r["cheapest"] or {}).get("price"), gap=r["gap"], stock=r["stock"], miles=r["miles"])
    meta = {"lead_comments": sum(1 for l in leads if l.get("comment")), "analysis": a, "assumptions": asm, "lead_states": {k: len(v) for k, v in states.items()}, "median_response_sec": med_rt, "response_n": n_rt, "lead_source": lead_src, "connected": conn, "class_counts": cls_counts, "demo_costs": len(demo_costs), "leads_total": len(leads), "costs_entered": sum(1 for r in rows if r["cost"]["source"] == "entered" and r["vin"] not in demo_costs)}
    return opps, meta

def _inv_units(ctx):
    return (read_json(os.path.join(A.TENANTS_DIR, ctx.tid, "inventory.json"), {}) or {}).get("units", [])

def _agent_opps(ctx, opps, rows, leads, asm, demo, conn):
    """Opportunities owned by specialists whose data we can really read. No data -> no opportunity (the roster shows 'needs data')."""
    afg, lcr = asm["avg_front_gross"], asm["lead_close_rate_pct"]
    units = _inv_units(ctx)
    tagv = "DEMO" if demo else "ACTUAL"
    def lead_value(n):
        if afg["value"] is None or lcr["value"] is None: return None, "Needs input: enter your average front gross and lead-to-sale rate (Assumptions).", []
        return round(n * afg["value"] * lcr["value"] / 100), f"{n} × ${afg['value']:,.0f} × {lcr['value']:g}% (average front gross × lead-to-sale rate, both dealer-entered)", [_inp("Average front gross", afg["value"], afg["tag"]), _inp("Lead-to-sale rate", f"{lcr['value']:g}%", lcr["tag"])]
    # Customer Psychology: leads whose own words show price / payment / trade sensitivity
    ps = [l for l in leads if l.get("comment") and not l.get("outcome") and any(w in l["comment"].lower() for w in AG.PRICE_WORDS)]
    if ps:
        v, f, inp = lead_value(len(ps))
        opps.append(dict(id=oid("psych", ctx.tid), dept="leads", type="psych_price_sensitive", agent="customer_psychology", cond=None, group={"count": len(ps), "names": [l["name"] for l in ps[:8]]},
            title=f"{len(ps)} open leads asked about price, payment or trade in their own words",
            what=f"{len(ps)} leads without a recorded outcome wrote about price, payment, out-the-door or trade value (read from the lead comment field; {tagv}).",
            why="A shopper who names price or payment wants that answered first. A reply that leads with it gets read; a generic reply does not.",
            recommendation="Reply to these leads with a price/payment-first message (drafted for approval). The rival-match drafts in Pricing are the natural first line when a rival is cheaper.",
            value=v, value_tag="ESTIMATED" if v is not None else None, overlap=True, formula=(f + ". Overlaps the individual lead opportunities, so it is NOT added to the total.") if v is not None else f,
            inputs=[_inp("Leads with price / payment / trade wording", len(ps), tagv, "matched on words in the customer's comment")] + inp, needs=None if v is not None else "average front gross and lead-to-sale rate",
            urgency=.6, confidence=.4, timef=.6, intent=.8, owner="internet_mgr", days=1, evidence={}, demo=demo))
    # Search Engine: listings that hide the price
    cfp = [u for u in units if u.get("call_for_price")]
    if cfp:
        opps.append(dict(id=oid("seo", ctx.tid), dept="inventory", type="seo_call_for_price", agent="search_engine", cond=None, group={"count": len(cfp), "names": [u.get("name") for u in cfp[:8]]},
            title=f"{len(cfp)} listings show 'call for price' instead of a price",
            what=f"{len(cfp)} of your {len(units)} published units show no price ({', '.join(str(u.get('stock_number')) for u in cfp[:6])}{'…' if len(cfp) > 6 else ''}).", why="Shoppers compare prices first; a listing with no price is skipped and cannot rank in price-sorted search.",
            recommendation="Decide a published price (or a stated reason) for each. Dealer Bot changes nothing on your site.",
            value=None, value_tag=None, formula="No dollar value: the extra leads a fixed listing would produce are not measured yet, so none is invented. Count from your published inventory.",
            inputs=[_inp("Listings with no price", len(cfp), "ACTUAL", "from the dealer site's published inventory")], needs=None, no_dollars=True,
            urgency=.5, confidence=.6, timef=.5, intent=.3, owner="gsm", days=2, evidence={}, demo=demo))
    # Creative Director: listings with no photo (real data only; the fictional demo units have none by design)
    nop = [u for u in units if not u.get("photo_url")] if not demo else []
    if nop:
        opps.append(dict(id=oid("photo", ctx.tid), dept="inventory", type="creative_photo_gap", agent="creative_director", cond=None, group={"count": len(nop), "names": [u.get("name") for u in nop[:8]]},
            title=f"{len(nop)} listings have no photo", what=f"{len(nop)} of {len(units)} published units have no photo on the dealer site.", why="Listings without photos get fewer clicks and look unsold or stale.",
            recommendation="Have the photo team shoot the missing units first, newest arrivals first.", value=None, value_tag=None, formula="No dollar value: click-through lost per missing photo is not measured. Count from your published inventory.",
            inputs=[_inp("Units with no photo", len(nop), "ACTUAL")], needs=None, no_dollars=True, urgency=.45, confidence=.6, timef=.5, intent=.3, owner="gsm", days=3, evidence={}, demo=demo))
    # CRO: advertised price depends on conditional offers
    cond = [u for u in units if (u.get("conditional_total") or 0) > 0]
    if cond:
        tot = sum(u["conditional_total"] for u in cond)
        opps.append(dict(id=oid("cro", ctx.tid), dept="pricing", type="cro_conditional", agent="cro", cond=None, group={"count": len(cond), "names": [u.get("name") for u in cond[:8]]},
            title=f"{len(cond)} listings show a price that depends on conditional offers",
            what=f"{len(cond)} units carry conditional offers (military, loyalty, finance) totalling {money(tot)} of possible discount that only some shoppers qualify for.", why="Shoppers compare the headline number. If a rival shows an unconditional price, your conditional one reads as higher.",
            recommendation="Decide which conditional offers to keep in the headline price and which to show separately. Nothing is changed automatically.", value=None, value_tag=None,
            formula="No dollar value: qualification rates are not measured. Count and offer totals are read from your published listings.", inputs=[_inp("Units with conditional offers", len(cond), "ACTUAL"), _inp("Total conditional offers", tot, "ACTUAL")], needs=None, no_dollars=True,
            urgency=.35, confidence=.5, timef=.3, intent=.3, owner="gsm", days=4, evidence={}, demo=demo))
    # Copywriting: customer drafts waiting for a manager
    try:
        pend = [a for a in ACT.list_actions(ctx.scope, "pending") if a["kind"] in ("lead_match", "lead_followup")]
    except Exception:
        pend = []
    if pend:
        v, f, inp = lead_value(len(pend))
        opps.append(dict(id=oid("copy", ctx.tid), dept="leads", type="copy_pending_drafts", agent="copywriting", cond=None, group={"count": len(pend), "names": [a.get("unit") if isinstance(a.get("unit"), str) else str((a.get("unit") or {}).get("name") or a["kind"]) for a in pend[:8]]},
            title=f"{len(pend)} customer messages are drafted and waiting for approval", what=f"{len(pend)} drafted customer messages sit in the Approvals queue. Nothing has been sent.", why="A drafted message does nothing until a manager approves it; speed matters for leads waiting on a price answer.",
            recommendation="Open Approvals and approve, edit or reject each draft.", value=v, value_tag="ESTIMATED" if v is not None else None, overlap=True, formula=(f + ". Overlaps lead opportunities: NOT added to the total.") if v is not None else f,
            inputs=[_inp("Drafts waiting", len(pend), "ACTUAL")] + inp, needs=None if v is not None else "average front gross and lead-to-sale rate", urgency=.7, confidence=.5, timef=.7, intent=.7, owner="internet_mgr", days=1, evidence={}, demo=demo))
    # Distributor: approved price that is not yet live on the site (MEASURED against the next read)
    dec = _dec(ctx); byvin = {r["vin"]: r for r in rows}; notlive = []
    for k, d in dec.items():
        sn = d.get("snapshot") or {}
        if sn.get("type") == "price_gap" and d.get("status") in ("Assigned", "In progress", "Waiting"):
            tgt = (d.get("override") or {}).get("target") or d.get("target"); r = byvin.get((sn.get("unit") or {}).get("vin"))
            if tgt and r and r["price"] is not None and r["price"] > tgt + 1: notlive.append((sn, r, tgt))
    if notlive:
        opps.append(dict(id=oid("dist", ctx.tid), dept="pricing", type="dist_not_live", agent="distributor", cond=None, group={"count": len(notlive), "names": [sn["unit"]["name"] for sn, r, t in notlive[:8]]},
            title=f"{len(notlive)} approved price changes are not live on your website yet",
            what="Approved: " + "; ".join(f"{sn['unit']['name']} target {money(t)}, site shows {money(r['price'])}" for sn, r, t in notlive[:4]) + ".", why="An approved price that never reaches the site protects nothing. Dealer Bot never edits your website; someone on your team must.",
            recommendation="Have the person who owns your website pricing apply these, then re-check after the next price read.", value=None, value_tag=None, formula="No separate dollars (they sit in the approved price opportunity). MEASURED: your latest public price read compared with the approved target.",
            inputs=[_inp("Approved changes not yet on site", len(notlive), "MEASURED")], needs=None, no_dollars=True, urgency=.85, confidence=.9, timef=.8, intent=.4, owner="gsm", days=1, evidence={}, demo=demo))
    # Analytics: completed actions with no recorded result
    nores = [k for k, d in dec.items() if d.get("status") == "Completed" and (d.get("result") or {}).get("usd") is None]
    if nores:
        opps.append(dict(id=oid("results", ctx.tid), dept="profit", type="analytics_results_missing", agent="analytics", cond=None, group={"count": len(nores), "names": []},
            title=f"{len(nores)} completed actions have no result recorded", what="Completed actions with no dollar result entered cannot show up in the scoreboard.", why="A scoreboard is only as honest as the results entered into it.",
            recommendation="Enter what actually happened on each (or write 0). Leave blank only if unknown.", value=None, value_tag=None, formula="No dollars: this is a data-quality task.", inputs=[_inp("Completed without a result", len(nores), "MEASURED")], needs=None, no_dollars=True,
            urgency=.3, confidence=.9, timef=.2, intent=.1, owner="gm", days=3, evidence={}, demo=demo))
    # CMO: where should effort go this week
    by = {}
    for o in opps:
        if o.get("value") and not o.get("overlap"): by[o["dept"]] = by.get(o["dept"], 0) + o["value"]
    tot = sum(by.values())
    if tot > 0:
        top = max(by, key=by.get); share = by[top] / tot
        if share >= .4:
            opps.append(dict(id=oid("cmo", ctx.tid, top), dept="profit", type="cmo_focus", agent="cmo", cond=None, title=f"Focus this week: {DEPT_LABEL[top]} holds {round(share * 100)}% of open exposure",
                what=f"{DEPT_LABEL[top]} carries {money(by[top])} of the {money(tot)} estimated exposure across areas with a formula.", why="Effort spread evenly across areas leaves the biggest exposure to age. The CMO specialist points the team at the biggest pile first.",
                recommendation=f"Make {DEPT_LABEL[top]} the first stop in the morning meeting and assign owners to its top items today.", value=None, value_tag=None, formula=f"Area open value ÷ total open value = {money(by[top])} ÷ {money(tot)} = {share:.0%}. Coordination only: no separate dollars.",
                inputs=[_inp(f"{DEPT_LABEL[top]} open exposure", by[top], "ESTIMATED"), _inp("All areas open exposure", tot, "ESTIMATED")], needs=None, no_dollars=True, urgency=.5, confidence=.7, timef=.5, intent=.3, owner="gm", days=0, evidence={}, demo=demo))

def l0(leads): return "DEMO" if leads and leads[0].get("tag") == "DEMO" else "ACTUAL"
ACT_LABEL = {"match": "match the rival", "split": "split the difference", "review": "review, then match", "raise": "raise"}
def short(iso_):
    return A.short_ct(iso_)

# ------------------------------------------------------------------ ranking + decisions
def _learning(ctx):
    h = [e for e in _hist(ctx) if e["action"] in ("approve", "reject", "modify", "snooze", "complete")]
    L = {}
    for e in h:
        t = L.setdefault(e["type"], {"type": e["type"], "dept": e["dept"], "approved": 0, "modified": 0, "rejected": 0, "snoozed": 0, "completed": 0})
        k = {"approve": "approved", "modify": "modified", "reject": "rejected", "snooze": "snoozed", "complete": "completed"}[e["action"]]
        t[k] += 1
    for t in L.values():
        dec = t["approved"] + t["rejected"] + t["modified"]
        t["decided"] = dec
        t["accept_rate"] = round((t["approved"] + t["modified"]) / dec, 2) if dec else None
        t["rank_adjust"] = round(max(.85, min(1.15, 1 + .3 * (t["accept_rate"] - .5))), 3) if dec >= 5 else 1.0
    return L

def _deadline(days, urgency):
    d = datetime.datetime.now().astimezone()
    if days == 0: return iso(d.replace(hour=17, minute=0, second=0, microsecond=0) if d.hour < 17 else d + datetime.timedelta(hours=4))
    return iso((d + datetime.timedelta(days=days)).replace(hour=17, minute=0, second=0, microsecond=0))

def rank(opps, learning):
    vals = [o["value"] for o in opps if o.get("value")]
    mx = max(vals) if vals else 1
    for o in opps:
        imp = min(1, math.sqrt((o["value"] or 0) / mx)) if o.get("value") else (.25 if o.get("no_dollars") else .15)
        adj = (learning.get(o["type"]) or {}).get("rank_adjust", 1.0)
        parts = {"impact": round(imp, 3), "urgency": o["urgency"], "probability": o["confidence"], "time_sensitivity": round(o["timef"], 3), "customer_or_intent": o["intent"]}
        raw = .35 * parts["impact"] + .20 * parts["urgency"] + .15 * parts["probability"] + .15 * parts["time_sensitivity"] + .15 * parts["customer_or_intent"]
        o["score"] = round(100 * raw * adj, 1)
        o["score_parts"] = parts; o["rank_adjust"] = adj
    opps.sort(key=lambda o: -o["score"])
    for i, o in enumerate(opps): o["rank"] = i + 1

def apply_decisions(ctx, opps):
    dec = _dec(ctx); now = datetime.datetime.now().astimezone()
    out = []
    for o in opps:
        d = dec.get(o["id"]) or {}
        o["agent"] = AG.agent_of(o)
        o["status"] = d.get("status", "New")
        o["owner"] = d.get("owner") or o["owner"]; o["owner_label"] = OWNER_LABEL(o["owner"])
        o["deadline"] = d.get("deadline") or _deadline(o.pop("days", 1), o["urgency"]); o.pop("days", None)
        o["notes"] = d.get("notes", []); o["result"] = d.get("result"); o["decision"] = {k: d.get(k) for k in ("decided_by", "decided_at", "override", "reason", "snooze_until", "link")} if d else None
        o["history"] = d.get("history", [])
        if o["status"] == "Snoozed":
            su = parse_dt(d.get("snooze_until"))
            if su and su <= now: o["status"] = "New"
        if o["status"] in ("Assigned", "In progress", "Waiting"):
            dl = parse_dt(o["deadline"])
            if dl and dl < now - datetime.timedelta(hours=24): o["status"] = "Expired"; o["expired_note"] = "Deadline passed more than a day ago and it was not completed. Reopen (Start) or complete it."
        o["can_act"] = R.can_act(ctx.role, o["dept"], o.get("cond"))
        o["can_view"] = R.can_view(ctx.role, o["dept"])
        # measured check for price decisions: has the site price reached the target?
        if o["type"] == "price_gap" and o["status"] in ("Assigned", "In progress", "Waiting", "Completed") and (d.get("override") or d.get("target")):
            tgt = (d.get("override") or {}).get("target") or d.get("target")
            o["measured"] = {"target": tgt, "current_price": o["unit"]["price"], "on_site": bool(tgt and o["unit"]["price"] is not None and o["unit"]["price"] <= tgt + 1),
                             "tag": "MEASURED", "note": "Compares your latest public price read with the approved target. It does not say whether the change caused a sale."}
        out.append(o)
    # decided/closed opportunities that dropped out of the fresh list (e.g., price already matched) stay visible as history entries
    live_ids = {o["id"] for o in out}
    for oid_, d in dec.items():
        if oid_ not in live_ids and d.get("snapshot") and d.get("status") in ("Assigned", "In progress", "Waiting", "Completed", "Rejected", "Expired"):
            s = dict(d["snapshot"]); s["agent"] = AG.agent_of(s); s.update(status=d["status"], owner=d.get("owner") or s.get("owner"), owner_label=OWNER_LABEL(d.get("owner") or s.get("owner")), deadline=d.get("deadline"), notes=d.get("notes", []), result=d.get("result"),
                                             history=d.get("history", []), gone=True, can_act=R.can_act(ctx.role, s.get("dept"), s.get("cond")), can_view=R.can_view(ctx.role, s.get("dept")), score=0, rank=None,
                                             decision={k: d.get(k) for k in ("decided_by", "decided_at", "override", "reason", "snooze_until", "link")})
            s["gone_note"] = "This opportunity no longer appears in the latest data (for example the price was already matched or the unit left the site)."
            out.append(s)
    return out

SNAP_KEYS = ("id", "dept", "type", "cond", "title", "what", "why", "recommendation", "value", "value_tag", "formula", "inputs", "unit", "lead", "group", "cls", "owner", "evidence", "needs", "target", "demo", "agent", "overlap", "no_dollars")

def decide(ctx, opp_id, action, body):
    opps, meta = build_opps(ctx); rank(opps, _learning(ctx))
    allo = apply_decisions(ctx, opps)
    o = next((x for x in allo if x["id"] == opp_id), None)
    if not o: raise KeyError("opportunity not found")
    if not R.can_view(ctx.role, o["dept"]) or not o["can_act"]:
        raise PermissionError(f"Your role ({R.label(ctx.role)}) cannot decide {DEPT_LABEL.get(o['dept'], o['dept'])} opportunities")
    with lock():
        dec = _dec(ctx); d = dec.get(opp_id) or {"history": [], "notes": []}
        d.setdefault("history", []); d.setdefault("notes", [])
        d["snapshot"] = {k: o.get(k) for k in SNAP_KEYS}
        cur = o["status"]; now = now_iso(); actor = ctx.actor
        note = str(body.get("note") or "")[:500]
        def H(what, extra=None): d["history"].append({"at": now, "by": actor, "role": ctx.role, "what": what, **(extra or {})})
        owner = body.get("owner")
        if owner is not None and owner != "bdc" and owner not in R.ROLES: raise ValueError("unknown owner role")
        if action == "approve":
            if cur in ("Completed", "Rejected"): raise ValueError(f"already {cur.lower()}")
            d["status"] = "Assigned"; d["decided_by"] = actor; d["decided_at"] = now
            if owner: d["owner"] = owner
            if body.get("deadline"): d["deadline"] = _dl(body["deadline"])
            d.setdefault("deadline", o["deadline"]); d.setdefault("owner", o["owner"])
            link = None
            if o["type"] == "price_gap":
                link = _make_price_drafts(ctx, o, d)
                d["link"] = link
            if o["type"] == "price_room":
                link = _make_price_drafts(ctx, o, d); d["link"] = link
            d["target"] = (d.get("override") or {}).get("target") or o.get("target")
            H("Approved recommendation" + (" (as modified)" if d.get("override") else ""), {"owner": d["owner"], "deadline": d["deadline"], "note": note}); ev = "approve"
        elif action == "modify":
            ov = dict(d.get("override") or {})
            if o["type"] in ("price_gap", "price_room"):
                t = _pf(body.get("price"))
                if t is None or t < 500 or t > 2_000_000: raise ValueError("price: a number between 500 and 2,000,000 is required")
                t = round(t)
                cur_price = o["unit"]["price"]
                if o["type"] == "price_gap" and t >= cur_price: raise ValueError("a price-match must be below the current advertised price")
                if o["type"] == "price_room" and t <= cur_price: raise ValueError("a raise must be above the current advertised price")
                fl, flwhy = _unit_floor(ctx, o["unit"]["vin"])
                if fl is not None and t < fl: raise ValueError(f"{money(t)} is below your floor of {money(fl)} ({flwhy}). Dealer Bot never drafts a price below the dealer's floor; change the floor first if that is intended.")
                cost = _unit_cost(ctx, o["unit"]["vin"])
                if cost is not None and t < cost and not body.get("confirm_below_cost"):
                    raise ValueError(f"{money(t)} is below the unit's cost ({money(cost)}). Confirm below-cost explicitly to proceed.")
                ov["target"] = t; ov["margin_check"] = None if cost is None else {"gross_after": round(t - cost), "basis": "from entered cost"}
            if owner: d["owner"] = owner
            if body.get("deadline"): d["deadline"] = _dl(body["deadline"])
            if body.get("recommendation"): ov["recommendation"] = str(body["recommendation"])[:400]
            if not (ov or owner or body.get("deadline")): raise ValueError("nothing to modify")
            d["override"] = ov; d["status"] = "Assigned" if cur in ("New", "Snoozed") else cur; d["decided_by"] = actor; d["decided_at"] = now
            d.setdefault("owner", o["owner"]); d.setdefault("deadline", o["deadline"])
            if o["type"] in ("price_gap", "price_room"):
                d["link"] = _make_price_drafts(ctx, o, d); d["target"] = ov["target"]
            H("Modified and approved", {"override": ov, "note": note}); ev = "modify"
        elif action == "assign":
            if not owner: raise ValueError("owner required")
            d["owner"] = owner
            if body.get("deadline"): d["deadline"] = _dl(body["deadline"])
            if cur in ("New", "Snoozed", "Expired"): d["status"] = "Assigned"
            d.setdefault("deadline", o["deadline"]); d.setdefault("decided_by", actor); d.setdefault("decided_at", now)
            H(f"Assigned to {OWNER_LABEL(owner)}", {"owner": owner, "deadline": d["deadline"], "note": note}); ev = "assign"
        elif action == "reject":
            d["status"] = "Rejected"; d["reason"] = str(body.get("reason") or note or "")[:300]; d["decided_by"] = actor; d["decided_at"] = now
            H("Rejected", {"reason": d["reason"]}); ev = "reject"
        elif action == "snooze":
            hrs = int(_pf(body.get("hours")) or 24); hrs = max(1, min(24 * 30, hrs))
            d["status"] = "Snoozed"; d["snooze_until"] = iso(datetime.datetime.now().astimezone() + datetime.timedelta(hours=hrs))
            H(f"Snoozed {hrs} h", {"until": d["snooze_until"]}); ev = "snooze"
        elif action in ("start", "wait", "reopen"):
            if cur in ("Completed", "Rejected") and action != "reopen": raise ValueError(f"already {cur.lower()}; reopen first")
            d["status"] = {"start": "In progress", "wait": "Waiting", "reopen": "New" if action == "reopen" else "In progress"}[action]
            if action == "start" and cur == "Expired": d["deadline"] = _deadline(1, .5)
            if action == "reopen": d.pop("result", None)
            H({"start": "Started work", "wait": "Marked waiting", "reopen": "Reopened"}[action], {"note": note}); ev = action
        elif action == "complete":
            res = {"by": actor, "at": now, "note": note, "tag": "USER INPUT"}
            v = body.get("result_usd")
            if v not in (None, ""):
                x = _pf(v)
                if x is None or abs(x) > 5_000_000: raise ValueError("result_usd: a dollar amount is required")
                res["usd"] = x
            d["status"] = "Completed"; d["result"] = res; d["completed_at"] = now
            H("Completed", {"note": note, "result_usd": res.get("usd")}); ev = "complete"
        elif action == "note":
            if not note: raise ValueError("note text required")
            d["notes"].append({"at": now, "by": actor, "role": ctx.role, "text": note}); H("Added a note", {"note": note}); ev = "note"
        else:
            raise ValueError("unknown action")
        dec[opp_id] = d; _save_dec(ctx, dec)
        log_event(ctx, o, ev, {k: v for k, v in {"owner": d.get("owner"), "deadline": d.get("deadline"), "note": note, "reason": d.get("reason"), "override": d.get("override"), "result_usd": (d.get("result") or {}).get("usd")}.items() if v})
    return {"ok": True, "status": d["status"], "opp_id": opp_id, "link": d.get("link"), "history": d["history"]}

def _dl(v):
    d = parse_dt(v)
    if not d: raise ValueError("deadline must be an ISO date/time")
    return iso(d)

def _unit_cost(ctx, vin):
    c = (_costs(ctx).get(vin) or {}).get("cost")
    if c is None and ctx.demo:
        inv = (read_json(os.path.join(A.TENANTS_DIR, ctx.tid, "inventory.json"), {}) or {}).get("units", [])
        u = next((u for u in inv if u["vin"] == vin), None)
        if u: c = round(u["advertised_price_with_fees"] * (0.925 + (int(vin[-2:], 16) % 9) / 200))
    return c

def _unit_floor(ctx, vin):
    a, _ = _analysis(ctx)
    r = next((x for x in a["rows"] if x["vin"] == vin), None)
    if not r: return None, None
    own = {"msrp": r["msrp"]}
    return A.floor_for(own, r["cost"], a["settings"])

def _make_price_drafts(ctx, o, d):
    """Create the pricing drafts in the approval queue (reprice + lead price-updates). The reprice draft is approved in the same step because the
    manager just approved it here; customer-facing lead drafts stay PENDING in the approval queue. Nothing is sent."""
    a, _ = _analysis(ctx)
    row = next((r for r in a["rows"] if r["vin"] == o["unit"]["vin"]), None)
    if not row: raise ValueError("unit no longer in the latest read")
    tgt = (d.get("override") or {}).get("target") or row["rec"].get("target")
    if not tgt: raise ValueError("no suggested price for this unit")
    row = json.loads(json.dumps(row))
    row["rec"]["target"] = tgt; row["rec"]["change"] = tgt - row["price"]
    if row["rec"]["action"] in ("hold", "none"): row["rec"]["action"] = "match"
    from ..pricing import leads_src as LS
    L = list(read_json(ctx.scope.p("leads.json"), []) or [])
    if ctx.mode == "account": L += LS.leads_for(ctx.tid)
    try:
        created = ACT.create_for_unit(ctx.scope, ctx.actor, row, ctx.cfg["store_name"], ctx.tid, L, None, ["reprice", "lead_match"])
    except ValueError as e:
        raise ValueError(str(e))
    rp = next((c for c in created if c["kind"] == "reprice"), None)
    if rp:
        dd = read_json(ctx.scope.p("actions.json"), {}) or {}
        if rp["id"] in dd:
            dd[rp["id"]]["recommendation"]["to"] = tgt; dd[rp["id"]]["recommendation"]["change"] = tgt - row["price"]
            dd[rp["id"]]["engine_opp"] = o["id"]
            atomic_write(ctx.scope.p("actions.json"), dd)
        try:
            ACT.approve(ctx.scope, ctx.actor, rp["id"], False)
        except ValueError:
            pass
    return {"reprice_action": rp["id"] if rp else None, "lead_drafts": [c["id"] for c in created if c["kind"] != "reprice"], "note": "Reprice recorded as approved. Customer drafts (if any) wait in the Approvals queue. Nothing was sent and nothing on your website changed."}

# ------------------------------------------------------------------ rival moves
def rival_moves(ctx, a, opps_by_vin, days=14):
    since = iso(datetime.datetime.now().astimezone() - datetime.timedelta(days=days))
    ev = [e for e in EV.read_events(ctx.tid, since_iso=since, only_significant=True, limit=600) if e["store_id"] != "own" and e["kind"] in ("price_drop", "price_rise") and e.get("key")]
    by_key = {}
    for r in a["rows"]:
        if r["key"]: by_key.setdefault((r["cond"], r["key"]), []).append(r)
    stock_of = {}
    try:
        cdir = os.path.join(A.TENANTS_DIR, ctx.tid, "competitors")
        for fn in os.listdir(cdir):
            if fn.endswith(".json"):
                for u in (read_json(os.path.join(cdir, fn), {}) or {}).get("units") or []:
                    if u.get("vin"): stock_of[u["vin"]] = u.get("stock_number") or u.get("stock")
    except Exception:
        pass
    out = []
    for e in ev:
        mine = by_key.get((e["cond"], e["key"]), [])
        if not mine: continue
        units = []
        for r in sorted(mine, key=lambda r: r["gap"] if r["gap"] is not None else 0)[:3]:
            rec = r["rec"]; m = rec.get("margin") or {}
            o = opps_by_vin.get(r["vin"])
            # strict window-sticker rule: only an exact sticker match with THE rival car that moved yields a gap / suggestion
            cp = next((c for c in r.get("comps") or [] if c.get("cid") == e["store_id"]), None)
            exact = bool(cp and cp.get("state") == "compared" and (cp.get("ref") or {}).get("vin") == e.get("vin") and (cp.get("sticker") or {}).get("status") == "exact")
            if not exact:
                lab = ((cp or {}).get("sticker") or {}).get("label") or (cp or {}).get("label") or "Not an exact window-sticker match"
                if cp and cp.get("state") == "compared": lab = "The car that moved is not your exact sticker match (your row's gap uses this rival's exact match)"
                units.append({"vin": r["vin"], "name": r["name"], "stock": r["stock"], "price": r["price"], "gap": None, "position": r["position"], "action": "none", "target": None, "change": None,
                              "confidence": None, "opp_id": None, "status": None, "can_act": False, "margin_check": None, "sticker_match": False, "match_label": lab,
                              "blocked": "No exact window-sticker match with the rival car that moved: no true gap and no suggestion.", "guardrails": []})
                continue
            units.append({"vin": r["vin"], "name": r["name"], "stock": r["stock"], "price": r["price"], "gap": r["gap"], "position": r["position"], "action": rec["action"], "target": rec.get("target"), "change": rec.get("change"), "sticker_match": True, "match_label": "Exact sticker match",
                          "confidence": r["confidence"], "opp_id": o["id"] if o else None, "status": o["status"] if o else None, "can_act": bool(o and o.get("can_act")),
                          "margin_check": ({"gross_after": m.get("gross_after"), "basis": m.get("basis")} if m.get("gross_after") is not None else None),
                          "blocked": rec.get("blocked_by"), "guardrails": rec.get("guardrails", [])[:2]})
        out.append({"id": e["id"], "at": e["at"], "rival": e["store"], "kind": e["kind"], "rival_unit": e["name"], "rival_vin": e.get("vin"), "rival_stock": stock_of.get(e.get("vin")), "from": e["from"], "to": e["to"], "delta": e["delta"], "units": units,
                    "source": f"{e['store']} public site, read {short(e['at'])}", "tag": "DEMO" if ctx.demo else "ACTUAL"})
    out.sort(key=lambda m: m["at"] or "", reverse=True)
    return out[:30]

# ------------------------------------------------------------------ overview
def cfg_refresh_hours(cfg):
    try: return max(3, min(24, int(cfg.get("refresh_hours") or 6)))
    except (TypeError, ValueError): return 6

def roster(ctx, allo, meta, learning, hist):
    """One entry per specialist: status, findings, dollars, decisions, accept rate. Honest: 'needs data' when its data is not connected."""
    conn = meta["connected"]; leads_n = meta.get("leads_total", 0)
    def has_data(a):
        i = a["id"]
        if i in ("outbound_sales",): return bool(conn.get("leads")), a["needs"]
        if i == "customer_psychology": return bool(conn.get("leads")) and (ctx.demo or meta.get("lead_comments", 0) > 0), a["needs"]
        if i in ("content_strategy", "social_media"): return bool(ctx.demo), a["needs"]
        return True, None
    out = []
    live = [o for o in allo if not o.get("gone")]
    for a in AG.AGENTS:
        if not R.can_view(ctx.role, a["dept"]): continue
        ok, need = has_data(a)
        mine = [o for o in live if o.get("agent") == a["id"] and o.get("can_view")]
        openo = [o for o in mine if o["status"] in ("New", "Assigned", "In progress", "Waiting", "Expired")]
        ev = [e for e in hist if AG.TYPE_AGENT.get(e.get("type")) == a["id"] and e["action"] not in ("note",) and R.can_view(ctx.role, e.get("dept"))]
        ap = sum(1 for e in ev if e["action"] in ("approve", "modify")); rj = sum(1 for e in ev if e["action"] == "reject")
        dec_n = ap + rj
        val = sum(o["value"] for o in openo if o.get("value") is not None and not o.get("overlap"))
        status = "needs data" if not ok else ("opportunity detected" if openo else "monitoring")
        out.append({"id": a["id"], "name": a["name"], "group": a["group"], "dept": a["dept"], "role": a["role"], "watches": a["watches"], "detects": a["detects"], "formula": a["formula"],
                    "owner": a["owner"], "owner_label": OWNER_LABEL(a["owner"]), "status": status, "needs": None if ok else need,
                    "open": len(openo), "total_found": len(mine), "open_value": None if not ok else val, "value_tag": ("DEMO" if ctx.demo else "ESTIMATED") if ok else None,
                    "opp_ids": [o["id"] for o in mine], "approved": ap, "rejected": rj, "decided": dec_n, "accept_rate": round(ap / dec_n, 2) if dec_n else None,
                    "history": [{"at": e["at"], "action": e["action"], "title": e.get("title"), "by": e.get("actor"), "role": e.get("role")} for e in ev[-8:]][::-1],
                    "can_act": R.can_act(ctx.role, a["dept"]), "tag": "DEMO" if ctx.demo else "ACTUAL"})
    return out

def overview(ctx):
    if ctx.demo: make_demo.ensure()
    if ctx.demo:
        try: EV.ingest(ctx.tid)
        except Exception: pass
    opps, meta = build_opps(ctx)
    learning = _learning(ctx)
    rank(opps, learning)
    allo = apply_decisions(ctx, opps)
    a = meta["analysis"]
    by_vin = {o["unit"]["vin"]: o for o in allo if o.get("unit") and o["type"] == "price_gap"}
    moves = rival_moves(ctx, a, by_vin) if R.can_view(ctx.role, "pricing") else []
    visible = [o for o in allo if o["can_view"]]
    live = [o for o in visible if not o.get("gone")]
    openish = [o for o in live if o["status"] in ("New", "Assigned", "In progress", "Waiting", "Expired")]
    counted = [o for o in openish if o.get("value") is not None and o["status"] != "Snoozed" and not o.get("overlap")]
    tot = sum(o["value"] for o in counted if o.get("value_tag") in ("ESTIMATED",))
    tot_demo = sum(o["value"] for o in counted if o.get("value_tag") == "DEMO")
    need = [o for o in openish if o.get("value") is None and not o.get("no_dollars")]
    depts = {}
    for d in R.DEPTS:
        if not R.can_view(ctx.role, d): continue
        dl = [o for o in live if o["dept"] == d]
        connected = meta["connected"].get(d, d in ("profit",))
        val = sum(o["value"] for o in dl if o.get("value") is not None and not o.get("overlap") and o["status"] in ("New", "Assigned", "In progress", "Waiting", "Expired"))
        depts[d] = {"id": d, "label": DEPT_LABEL[d], "connected": connected, "needs": None if connected else NEEDS.get(d), "opps": len(dl), "open": sum(1 for o in dl if o["status"] in ("New", "Expired")),
                    "value": val if connected else None, "needs_input": sum(1 for o in dl if o.get("value") is None and not o.get("no_dollars")),
                    "state": "attention" if (connected and any(o["status"] == "Expired" or (o["urgency"] >= .85 and o["status"] == "New") for o in dl)) else ("opportunity" if (connected and val > 0) else ("off" if not connected else "normal")), "tag": "DEMO" if ctx.demo else "ESTIMATED"}
    # scoreboard
    hist = _hist(ctx); dec = _dec(ctx)
    sb = {}
    for o in visible:
        s = sb.setdefault(o["dept"], {"found": 0, "found_value": 0, "actioned": 0, "actioned_value": 0, "completed": 0, "rejected": 0, "result_usd": 0, "results_entered": 0, "measured": 0})
        s["found"] += 1
        if o.get("value") is not None: s["found_value"] += o["value"]
        if o["status"] in ("Assigned", "In progress", "Waiting", "Completed", "Expired"):
            s["actioned"] += 1; s["actioned_value"] += o.get("value") or 0
        if o["status"] == "Completed": s["completed"] += 1
        if o["status"] == "Rejected": s["rejected"] += 1
        r = o.get("result") or {}
        if r.get("usd") is not None: s["result_usd"] += r["usd"]; s["results_entered"] += 1
        if (o.get("measured") or {}).get("on_site"): s["measured"] += 1
    today = datetime.datetime.now().astimezone().date()
    def d_of(e): 
        d = parse_dt(e["at"]); return d.date() if d else None
    yd = today - datetime.timedelta(days=1)
    yhist = [e for e in hist if d_of(e) == yd and e["action"] not in ("note",)]
    thist = [e for e in hist if d_of(e) == today and e["action"] not in ("note",)]
    top = [o for o in live if o["status"] in ("New", "Expired") and o["can_view"]][:5]
    stat = a["summary"]
    fresh = stat["freshness"]
    cnt = meta["lead_states"]
    briefing = {"date": today.isoformat(), "greeting": "Good morning" if datetime.datetime.now().hour < 12 else ("Good afternoon" if datetime.datetime.now().hour < 17 else "Good evening"),
                "lines": [], "top5": [o["id"] for o in top], "yesterday": {"decisions": len(yhist), "approved": sum(1 for e in yhist if e["action"] in ("approve", "modify")), "rejected": sum(1 for e in yhist if e["action"] == "reject"), "completed": sum(1 for e in yhist if e["action"] == "complete"), "events": yhist[-8:]},
                "today": {"decisions": len(thist), "events": thist[-10:]}}
    L = briefing["lines"]
    L.append(f"{stat['by_condition']['new']['higher'] + stat['by_condition']['used']['higher']} of your {stat['units']} units are priced above a rival's matching unit ({money(stat['at_risk_dollars_total'])} of total advertised-price gap, not profit).")
    if moves: L.append(f"{len(moves)} rival price moves in the last 14 days touch units you stock; the newest is {moves[0]['rival']} {'dropping' if moves[0]['kind']=='price_drop' else 'raising'} a {moves[0]['rival_unit']} by {money(abs(moves[0]['delta']))}.")
    ac = meta["class_counts"]
    if ac: L.append("Inventory age: " + ", ".join(f"{v} {k}" for k, v in sorted(ac.items(), key=lambda x: -x[1])) + " (classification rules are shown on each unit).")
    if meta["connected"]["leads"]:
        L.append(f"Leads: {cnt['hot']} hot (new, no reply yet), {cnt['at_risk']} at risk (unanswered), {cnt['follow_up']} due a follow-up, {cnt['reactivation']} stale." + (f" Median first-reply time {int(meta['median_response_sec']//60)} min over {meta['response_n']} answered leads." if meta["median_response_sec"] is not None else ""))
    else: L.append("Leads: not connected. Connect your CRM lead feed to see response times and missed leads.")
    if need: L.append(f"{len(need)} opportunities have no dollar value yet because an input is missing (unit costs, average front gross, holding cost). Enter them under Assumptions.")
    eod = {"recommended_today": sum(1 for o in live if o["status"] in ("New", "Assigned", "In progress", "Waiting", "Expired", "Completed") and (parse_dt((o.get("decision") or {}).get("decided_at")) or datetime.datetime.now().astimezone()).date() == today) if False else len(top),
           "decided_today": len(thist), "completed_today": sum(1 for e in thist if e["action"] == "complete"), "carry": [o["id"] for o in live if o["status"] in ("New", "Assigned", "In progress", "Waiting", "Expired")][:12],
           "results_today": [e for e in thist if e["action"] == "complete"][-6:]}
    stores = [{"id": s["id"], "name": s["name"], "captured_at": s["captured_at"], "age_hours": s["age_hours"], "state": s["state"], "status": s["status"], "errors": s["errors"], "last_attempt": s.get("last_attempt")} for s in a["stores"]]
    rh = cfg_refresh_hours(ctx.cfg)
    nxt = None
    cap = parse_dt(fresh.get("oldest_capture"))
    if cap: nxt = iso(cap + datetime.timedelta(hours=rh))
    chk = read_json(ctx.scope.shared("manual_check.json"), {}) or {}
    total_learn = sum(t["decided"] for t in learning.values())
    return {"tenant": {"id": ctx.tid, "name": ctx.cfg["store_name"], "demo": ctx.demo, "brands": ctx.cfg.get("brands"), **({"review": True, "review_label": ctx.cfg.get("review_label") or "Private review view", "website": ctx.cfg.get("website_url"), "rivals": [{"name": c.get("name"), "website": c.get("website_url")} for c in ctx.cfg.get("competitors", [])]} if ctx.cfg.get("review") else {})}, "role": ctx.role, "role_label": R.label(ctx.role), "mode": ctx.mode,
            "roles": {k: {"label": v["label"], "view": v["view"], "act": v["act"]} for k, v in R.ROLES.items()}, "owner_options": [{"id": k, "label": v["label"]} for k, v in R.ROLES.items() if k != "salesperson"] + [{"id": "bdc", "label": "BDC"}],
            "generated_at": now_iso(), "depts": depts, "opps": visible, "totals": {"estimated": tot, "demo": tot_demo, "counted": len(counted), "needs_input": len(need), "open": len(openish), "tag": "DEMO" if ctx.demo else "ESTIMATED",
            "note": "Sum of dollar values that have a documented formula (see 'How calculated' on each). Exposures and estimates, not forecasts or promises. Opportunities without inputs are counted separately and NOT valued."},
            "agents": roster(ctx, allo, meta, learning, hist), "kpis": ({"service": [dict(label=a, value=b, tag=c) for a, b, c in demo_dept.service_kpis()], "fi": [dict(label=a, value=b, tag=c) for a, b, c in demo_dept.fi_kpis()], "retention": [dict(label=a, value=b, tag=c) for a, b, c in demo_dept.retention_kpis()]} if ctx.demo else {}), "rival_moves": moves, "freshness": {"stores": stores, "worst": fresh, "refresh_hours": rh, "next_expected": nxt, "manual": chk, "demo": ctx.demo,
                "cadence_note": f"Prices are re-read from each dealer's public site about every {rh} hours (not real time). Reads honor robots.txt and each site's Crawl-delay; site terms of use have not been reviewed yet."},
            "assumptions": meta["assumptions"], "learning": {"by_type": list(learning.values()), "decisions": total_learn, "note": "Accept/reject rates per recommendation type. After 5 decisions on a type, its rank is nudged by up to ±15%. It only reorders; it never hides or auto-acts."},
            "scoreboard": sb, "briefing": briefing, "eod": eod, "lead_source": meta["lead_source"], "connected": meta["connected"], "class_counts": meta["class_counts"], "response": {"median_sec": meta["median_response_sec"], "n": meta["response_n"], "lead_states": meta["lead_states"]},
            "inventory": {"units": stat["units"], "new": stat["by_condition"]["new"]["units"], "used": stat["by_condition"]["used"]["units"], "costs_entered": meta["costs_entered"], "demo_costs": meta["demo_costs"], "captured": fresh.get("oldest_capture")},
            "tags": {"ACTUAL": "Read from a real source (dealer site, CRM feed)", "DEMO": "Simulated demo data, fictional", "USER INPUT": "Typed in by the dealer", "ESTIMATED": "Computed from a formula shown on the item", "MEASURED": "Observed in data after the fact, no causation claimed", "FORECAST": "A projection (Dealer Bot makes none today)"}}

def inventory_view(ctx, q):
    a, demo_costs = _analysis(ctx); st = a["settings"]
    rows = []
    for r in a["rows"]:
        k = classify_unit(r, st)
        rows.append({"vin": r["vin"], "stock": r["stock"], "name": r["name"], "cond": r["cond"], "price": r["price"], "msrp": r["msrp"], "days": r["days"], "miles": r["miles"], "color": r["color"], "photo": r["photo"], "position": r["position"], "gap": r["gap"],
                     "confidence": r["confidence"], "rec_action": r["rec"]["action"], "rec_target": r["rec"].get("target"), "rec_why": r["rec"]["reasoning"][:3], "guardrails": r["rec"]["guardrails"],
                     "cls": k[0] if k else None, "cls_flag": k[1] if k else None, "cls_why": k[2] if k else None,
                     "cost": r["cost"]["eff_cost"], "cost_tag": ("DEMO" if r["vin"] in demo_costs else "USER INPUT") if r["cost"]["eff_cost"] is not None else None, "cost_assumed": bool(r["cost"]["assumed"]), "gross_now": r["cost"]["gross_now"], "opp_id": oid("price", r["vin"]) if r["rec"]["action"] in ("match", "split", "review") and r["opp"] else None,
                     "rival": r["cheapest"]["name"] if r["cheapest"] else None, "rival_price": r["cheapest"]["price"] if r["cheapest"] else None, "url": r["url"], "captured_at": r["captured_at"]})
    return {"units": rows, "captured": a["summary"]["freshness"]["oldest_capture"], "aged_days": st["aged_days"], "tag": "DEMO" if ctx.demo else "ACTUAL",
            "rules": ["LIQUIDATE — MANAGER REVIEW: 120+ days listed.", "ACCELERATE: 60+ days and a rival lists the same unit cheaper.", "MARKET: 60+ days but price is fine; push exposure.", "PROTECT GROSS: under 60 days and you are below the rival by the raise threshold."]}
