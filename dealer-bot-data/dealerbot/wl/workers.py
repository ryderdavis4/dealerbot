"""Bot workers (SAFE MODE). Job queue + agent interface + adapters.

  job (queued) -> agent.plan(job, adapter) -> DRAFT(s) in the tenant's Approval Inbox (pending)
  manager approves / edits / rejects -> approved drafts are handed to execute(), which today NEVER executes:
  the only adapter is the simulation (dry-run) adapter, real browser automation against VinSolutions / vAuto / a DMS is
  not built, and DEALERBOT_SENDING_ENABLED stays 0. Nothing is sent, changed or submitted anywhere.

Everything is per tenant: jobs.json, drafts.json, actions.jsonl live in the tenant's own directory."""
import os, re, json, queue, threading, secrets, datetime, time, traceback
from . import store, connections

CATEGORIES = {
    "leads": {"name": "Leads", "system": "VinSolutions", "tool": "vinsolutions", "what": "Follow-up drafts for open leads"},
    "dealer_trades": {"name": "Dealer trades", "system": "vAuto", "tool": "vauto", "what": "Dealer-trade request drafts"},
    "pricing": {"name": "Pricing", "system": "vAuto", "tool": "vauto", "what": "Price-review drafts for aged units"},
    "appraisal": {"name": "Used-car ordering / appraisal", "system": "vAuto", "tool": "vauto", "what": "Appraisal worksheets and acquisition-list drafts"},
    "paperwork": {"name": "Paperwork email", "system": "DMS / email", "tool": "dms", "what": "Deal-paperwork email drafts"},
}
PLACEHOLDER_RE = re.compile(r"\[(?:LINK|URL|LINK HERE|INSERT[^\]]*|[A-Za-z ]*NAME|DATE|PHONE|EMAIL)\]", re.I)
MAX_PENDING_JOBS = 50
MAX_DRAFTS = 1000
MAX_ACTIONS_READ = 500
q = queue.Queue(maxsize=2000)

class WErr(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

def sending_enabled():
    return (os.environ.get("DEALERBOT_SENDING_ENABLED") or "0").strip().lower() in ("1", "true", "yes", "on")

def _id(p):
    return p + "_" + secrets.token_hex(8)

def no_placeholders(text):
    """Drafts must never carry template placeholders such as '[LINK]'. Raise instead of shipping one."""
    if PLACEHOLDER_RE.search(text or ""):
        raise WErr(500, "draft contains an unfilled placeholder")
    return text

# ---------------- action log ----------------
def log_action(tid, agent, action, status, actor, **detail):
    rec = {"at": store.now_iso(), "agent": agent, "action": action, "status": status, "actor": actor}
    rec.update({k: v for k, v in detail.items() if v is not None})
    store.append(tid, "actions.jsonl", rec)
    return rec

def actions(tid, n=MAX_ACTIONS_READ):
    return list(reversed(store.tail(tid, "actions.jsonl", n)))

# ---------------- settings: per-category automation toggles (default OFF) ----------------
def settings(tid):
    s = store.read(tid, "settings.json", {}) or {}
    auto = {k: bool((s.get("automation") or {}).get(k, False)) for k in CATEGORIES}
    return {"automation": auto, "updated_at": s.get("updated_at"), "updated_by": s.get("updated_by")}

def set_automation(tid, changes, actor):
    with store.lock(tid):
        s = store.read(tid, "settings.json", {}) or {}
        a = s.setdefault("automation", {})
        for k, v in (changes or {}).items():
            if k not in CATEGORIES or not isinstance(v, bool):
                raise WErr(400, "unknown category or non-boolean value")
            a[k] = v
            log_action(tid, CATEGORIES[k]["name"], "automation_toggle", "on" if v else "off", actor)
        s.update(updated_at=store.now_iso(), updated_by=actor)
        store.write(tid, "settings.json", s)
    return settings(tid)

# ---------------- adapters ----------------
class Adapter:
    name = "base"; live = False
    def describe(self): return self.name

class SimulationAdapter(Adapter):
    """Dry-run: reads only the tenant's own stored data (inventory read from its public website, or DEMO DATA),
    never logs in to or calls VinSolutions, vAuto or a DMS."""
    name = "simulation (dry-run)"; live = False
    def inventory(self, tid):
        t = store.tenant(tid) or {}
        src = (t.get("inventory_source") or {})
        eng = src.get("engine_tenant")
        if not eng or eng != tid:          # isolation: a tenant can only ever read the engine inventory with its OWN id
            return None, None
        from .. import engine
        try:
            with open(os.path.join(engine.TENANTS, tid, "inventory.json")) as f:
                inv = json.load(f)
        except (OSError, ValueError):
            return None, None
        label = "DEMO DATA" if t.get("demo") or inv.get("simulated") else "ACTUAL"
        return inv, {"label": label, "source": src.get("source_label") or "dealer website listings", "as_of": inv.get("captured_at")}

class LiveAdapter(Adapter):
    """Placeholder for real browser automation. Deliberately NOT implemented: it needs dealer credentials, written
    authorization and Ryder Davis's explicit approval before it may ever touch a live system."""
    name = "live (not built)"; live = True
    def __getattr__(self, item):
        raise WErr(403, "Live automation is not built. Requires dealer credentials, written authorization and Ryder's approval.")

def adapter_for(tid, category):
    return SimulationAdapter()      # the ONLY adapter used. LiveAdapter is never selected.

# ---------------- agents ----------------
def _money(v):
    return f"${v:,.0f}" if isinstance(v, (int, float)) else "not listed"

def _store_name(tid):
    t = store.tenant(tid) or {}
    return ((t.get("brand") or {}).get("display_name")) or t.get("id")

def _s(body, k, n=200):
    v = body.get(k)
    if v is None: return ""
    if not isinstance(v, str): raise WErr(400, f"{k} must be text")
    v = v.strip()
    if len(v) > n: raise WErr(400, f"{k} too long")
    return v

DEMO_LEADS = [
    {"customer_name": "Jordan Example", "contact": "jordan@example.com", "vehicle_interest": "", "last_note": "Asked about availability on a used SUV (fictional lead)."},
    {"customer_name": "Casey Sample", "contact": "casey@example.com", "vehicle_interest": "", "last_note": "Requested a trade-in estimate (fictional lead)."},
]

class Agent:
    category = None
    def plan(self, tid, job, adapter):  # -> list of draft dicts
        raise NotImplementedError

class LeadsAgent(Agent):
    category = "leads"
    def plan(self, tid, job, adapter):
        inp = job.get("input") or {}
        t = store.tenant(tid) or {}
        leads, label = [], "USER INPUT"
        if inp.get("customer_name"):
            leads = [{"customer_name": _s(inp, "customer_name", 80), "contact": _s(inp, "contact", 120),
                      "vehicle_interest": _s(inp, "vehicle_interest", 40), "last_note": _s(inp, "last_note", 400)}]
        elif t.get("demo"):
            leads, label = DEMO_LEADS, "DEMO DATA"
        else:
            raise WErr(400, "VinSolutions is not connected for live reads, so there are no leads to read. Type a lead's details (USER INPUT) to draft a follow-up.")
        inv, meta = adapter.inventory(tid)
        out = []
        for L in leads:
            unit = None
            if inv and L.get("vehicle_interest"):
                unit = next((u for u in inv.get("units") or [] if L["vehicle_interest"] in (u.get("stock_number"), u.get("vin"))), None)
            veh = unit.get("name") if unit else "the vehicle you asked about"
            lines = [f"Hi {L['customer_name'].split(' ')[0]},", "",
                     f"Thanks for reaching out to {_store_name(tid)} about {veh}. I wanted to follow up and see if you have any questions or would like to set a time to come in."]
            if unit and unit.get("detail_url", "").startswith("https://"):
                lines += ["", f"Here are the details: {unit['detail_url']}"]
            lines += ["", "Thanks,", f"{_store_name(tid)}"]
            out.append({"title": f"Follow-up to {L['customer_name']}", "action": "send_followup",
                        "to": L.get("contact") or "", "body": "\n".join(lines),
                        "context": L.get("last_note") or "", "data_label": label,
                        "data_source": "typed by a manager" if label == "USER INPUT" else "fictional demo leads"})
        return out

class PricingAgent(Agent):
    category = "pricing"
    def plan(self, tid, job, adapter):
        inv, meta = adapter.inventory(tid)
        if not inv:
            raise WErr(400, "No inventory has been read for this store yet. Add the website / inventory feed URL first.")
        stock = _s(job.get("input") or {}, "stock_number", 40)
        units = [u for u in inv.get("units") or [] if u.get("status", "In Stock") == "In Stock" and not u.get("in_transit")]
        if stock:
            units = [u for u in units if stock in (u.get("stock_number"), u.get("vin"))]
            if not units: raise WErr(404, "That stock number / VIN is not in the inventory read for this store.")
        def d(u):
            try: return datetime.datetime.strptime(u.get("inventory_date") or "", "%Y/%m/%d")
            except ValueError: return None
        dated = sorted([u for u in units if d(u)], key=d)[:5] if not stock else units[:1]
        if not dated:
            raise WErr(400, "No units with an inventory date were found in the listings.")
        out = []
        today = datetime.datetime.now()
        for u in dated:
            dt = d(u); days = (today - dt).days if dt else None
            price = u.get("advertised_headline_price") or u.get("dealer_price")
            body = "\n".join([
                f"Price review: {u.get('name')} · Stock {u.get('stock_number') or '(none)'} · VIN {u.get('vin')}",
                f"Advertised price: {_money(price)} [{meta['label']}, {meta['source']}, read {meta['as_of']}]",
                f"MSRP: {_money(u.get('msrp'))} [{meta['label']}]",
                f"Inventory date on the listing: {u.get('inventory_date') or 'not listed'} [{meta['label']}]" + (f" · {days} days ago (ESTIMATED from that date)" if days is not None else ""),
                "Proposed new price: (manager enters this – USER INPUT). Dealer Bot does not invent a price.",
                "Dry-run: nothing is changed in vAuto or on the website."])
            out.append({"title": f"Review price · Stock {u.get('stock_number') or u.get('vin')}", "action": "propose_price_change",
                        "to": "vAuto (not connected)", "body": body, "data_label": meta["label"], "data_source": meta["source"],
                        "payload": {"vin": u.get("vin"), "stock_number": u.get("stock_number"), "current_price": price, "proposed_price": None}})
        return out

class DealerTradeAgent(Agent):
    category = "dealer_trades"
    def plan(self, tid, job, adapter):
        inp = job.get("input") or {}
        partner, veh = _s(inp, "partner_dealer", 120), _s(inp, "vehicle", 120)
        if not partner or not veh:
            raise WErr(400, "Enter the partner dealer and the vehicle (stock # / VIN / description).")
        direction = inp.get("direction") if inp.get("direction") in ("we_need", "they_need") else "we_need"
        notes = _s(inp, "notes", 400)
        ask = (f"we are looking to trade for {veh} from your inventory" if direction == "we_need"
               else f"we can send {veh} from our inventory in a trade")
        body = "\n".join([f"Hello {partner} team,", "", f"This is {_store_name(tid)}: {ask}. Could you confirm availability and the unit you would want in return?",
                          *(["", f"Notes: {notes}"] if notes else []), "", "Thanks,", _store_name(tid)])
        return [{"title": f"Dealer trade request · {partner}", "action": "dealer_trade_request", "to": partner, "body": body,
                 "data_label": "USER INPUT", "data_source": "typed by a manager"}]

class AppraisalAgent(Agent):
    category = "appraisal"
    def plan(self, tid, job, adapter):
        inp = job.get("input") or {}
        vin = _s(inp, "vin", 17).upper()
        if not re.fullmatch(r"[A-HJ-NPR-Z0-9]{17}", vin):
            raise WErr(400, "Enter a 17-character VIN.")
        miles = inp.get("mileage")
        if miles not in (None, "") and (not isinstance(miles, (int, float)) or miles < 0 or miles > 2_000_000):
            raise WErr(400, "mileage must be a number")
        src = _s(inp, "source", 60) or "trade-in"
        body = "\n".join([f"Appraisal worksheet · VIN {vin}", f"Source: {src} [USER INPUT]",
                          f"Mileage: {miles if miles not in (None, '') else 'not entered'} [USER INPUT]",
                          f"Condition notes: {_s(inp, 'condition', 400) or 'none entered'} [USER INPUT]",
                          "Market value: not estimated. vAuto is not connected and Dealer Bot does not invent a value.",
                          "Manager enters the ACV / offer (USER INPUT) before approving.",
                          "On approval this unit would be added to the acquisition list (dry-run: nothing is ordered or bought)."])
        return [{"title": f"Appraisal / acquisition · {vin}", "action": "appraisal_acquisition", "to": "vAuto (not connected)", "body": body,
                 "data_label": "USER INPUT", "data_source": "typed by a manager", "payload": {"vin": vin, "mileage": miles, "acv": None}}]

class PaperworkAgent(Agent):
    category = "paperwork"
    def plan(self, tid, job, adapter):
        inp = job.get("input") or {}
        cust, deal, to = _s(inp, "customer_name", 80), _s(inp, "deal_number", 40), _s(inp, "to", 160)
        docs = inp.get("documents") or []
        if not cust or not to:
            raise WErr(400, "Enter the customer name and who the email goes to.")
        if not isinstance(docs, list) or len(docs) > 20 or not all(isinstance(d, str) and len(d) < 120 for d in docs):
            raise WErr(400, "documents: list of short names")
        body = "\n".join([f"Subject: Deal paperwork{(' · ' + deal) if deal else ''} · {cust}", "", "Hi,", "",
                          f"Please find the paperwork for {cust}{(' (deal ' + deal + ')') if deal else ''}." +
                          (" Documents: " + ", ".join(docs) + "." if docs else ""), "", "Thanks,", _store_name(tid)])
        return [{"title": f"Paperwork email · {cust}", "action": "send_paperwork_email", "to": to, "body": body,
                 "data_label": "USER INPUT", "data_source": "typed by a manager"}]

AGENTS = {a.category: a for a in (LeadsAgent(), PricingAgent(), DealerTradeAgent(), AppraisalAgent(), PaperworkAgent())}

# ---------------- jobs ----------------
def _jobs(tid): return store.read(tid, "jobs.json", []) or []
def _drafts(tid): return store.read(tid, "drafts.json", []) or []

def enqueue(tid, category, inp, actor, trigger="manual"):
    if category not in AGENTS:
        raise WErr(400, "unknown job type")
    if inp is not None and not isinstance(inp, dict):
        raise WErr(400, "input must be an object")
    with store.lock(tid):
        jobs = _jobs(tid)
        if sum(1 for j in jobs if j["status"] in ("queued", "running")) >= MAX_PENDING_JOBS:
            raise WErr(429, "too many queued jobs for this store")
        job = {"id": _id("job"), "tid": tid, "category": category, "agent": CATEGORIES[category]["name"], "input": inp or {},
               "status": "queued", "trigger": trigger, "created_at": store.now_iso(), "created_by": actor, "mode": "dry-run"}
        jobs.append(job); store.write(tid, "jobs.json", jobs[-500:])
    log_action(tid, job["agent"], "job_queued", "queued", actor, job_id=job["id"], trigger=trigger)
    try: q.put_nowait((tid, job["id"]))
    except queue.Full: pass
    return job

def run_job(tid, job_id):
    with store.lock(tid):
        jobs = _jobs(tid)
        job = next((j for j in jobs if j["id"] == job_id), None)
        if not job or job["status"] != "queued":
            return job
        job["status"] = "running"; job["started_at"] = store.now_iso(); store.write(tid, "jobs.json", jobs)
    adapter = adapter_for(tid, job["category"])
    try:
        planned = AGENTS[job["category"]].plan(tid, job, adapter)
        made = []
        for p in planned:
            no_placeholders(p.get("body")); no_placeholders(p.get("title"))
            d = {"id": _id("dr"), "tid": tid, "job_id": job_id, "category": job["category"], "agent": job["agent"],
                 "system": CATEGORIES[job["category"]]["system"], "adapter": adapter.name, "simulated": True,
                 "status": "pending", "edited": False, "created_at": store.now_iso(), "decided_at": None, "decided_by": None,
                 "execution": {"status": "not_executed", "reason": "awaiting manager approval"}, "history": []}
            d.update(p); made.append(d)
        with store.lock(tid):
            ds = _drafts(tid) + made
            store.write(tid, "drafts.json", ds[-MAX_DRAFTS:])
            jobs = _jobs(tid); job = next(j for j in jobs if j["id"] == job_id)
            job.update(status="drafts_ready", finished_at=store.now_iso(), drafts=[d["id"] for d in made]); store.write(tid, "jobs.json", jobs)
        for d in made:
            log_action(tid, d["agent"], d["action"], "draft_pending_approval", "bot (" + adapter.name + ")", job_id=job_id, draft_id=d["id"], title=d["title"])
    except WErr as e:
        with store.lock(tid):
            jobs = _jobs(tid); job = next(j for j in jobs if j["id"] == job_id)
            job.update(status="needs_input", finished_at=store.now_iso(), message=e.msg); store.write(tid, "jobs.json", jobs)
        log_action(tid, job["agent"], "job_needs_input", "needs_input", "bot", job_id=job_id, message=e.msg)
    except Exception:
        with store.lock(tid):
            jobs = _jobs(tid); job = next(j for j in jobs if j["id"] == job_id)
            job.update(status="error", finished_at=store.now_iso(), message="internal error"); store.write(tid, "jobs.json", jobs)
        log_action(tid, job["agent"], "job_error", "error", "bot", job_id=job_id)
        traceback.print_exc()
    return next(j for j in _jobs(tid) if j["id"] == job_id)

def jobs(tid, n=100):
    return list(reversed(_jobs(tid)))[:n]

# ---------------- approvals ----------------
def drafts(tid, status=None):
    ds = list(reversed(_drafts(tid)))
    return [d for d in ds if status in (None, d["status"])]

def _get(ds, did):
    d = next((x for x in ds if x["id"] == did), None)
    if not d: raise WErr(404, "draft not found")
    return d

def decide(tid, did, decision, approver, actor, edits=None):
    approver = (approver or "").strip()
    if decision not in ("approve", "reject", "edit"):
        raise WErr(400, "bad decision")
    if decision != "edit" and (not approver or len(approver) > 80):
        raise WErr(400, "Type the approving manager's name.")
    with store.lock(tid):
        ds = _drafts(tid); d = _get(ds, did)
        if d["status"] != "pending":
            raise WErr(409, f"draft is already {d['status']}")
        if decision == "edit" or edits:
            if not isinstance(edits, dict): raise WErr(400, "edits must be an object")
            changed = []
            for k in ("body", "to", "title"):
                if k in edits:
                    v = edits[k]
                    if not isinstance(v, str) or len(v) > 6000: raise WErr(400, f"{k} must be text")
                    no_placeholders(v); d[k] = v; changed.append(k)
            if isinstance(d.get("payload"), dict):
                for k in ("proposed_price", "acv"):
                    if k in (edits.get("payload") or {}) and k in d["payload"]:
                        v = edits["payload"][k]
                        if v is not None and (not isinstance(v, (int, float)) or v < 0 or v > 10_000_000): raise WErr(400, f"{k} must be a number")
                        d["payload"][k] = v; d.setdefault("labels", {})[k] = "USER INPUT"; changed.append(k)
            if changed:
                d["edited"] = True; d["history"].append({"at": store.now_iso(), "by": actor, "edit": changed})
        if decision in ("approve", "reject"):
            d["status"] = "approved" if decision == "approve" else "rejected"
            d["decided_at"] = store.now_iso(); d["decided_by"] = approver; d["decided_via"] = actor
            d["history"].append({"at": d["decided_at"], "by": approver, "decision": d["status"]})
        store.write(tid, "drafts.json", ds)
    log_action(tid, d["agent"], d["action"], {"approve": "approved", "reject": "rejected", "edit": "edited"}[decision], actor,
               approved_by=approver if decision == "approve" else None, rejected_by=approver if decision == "reject" else None, draft_id=did)
    if decision == "approve":
        execute(tid, did)
    return _get(_drafts(tid), did)

def execute(tid, did):
    """Hand an APPROVED draft to its adapter. In safe mode this never executes; it records why."""
    with store.lock(tid):
        ds = _drafts(tid); d = _get(ds, did)
        if d["status"] != "approved":
            raise WErr(409, "only an approved draft can be handed off")
        adapter = adapter_for(tid, d["category"])
        if not sending_enabled():
            reason = "Not executed: safe mode (DEALERBOT_SENDING_ENABLED=0). Nothing was sent or changed."
        elif not adapter.live:
            reason = "Not executed: dry-run adapter only. No live VinSolutions / vAuto / DMS automation exists yet."
        else:                                           # unreachable today: adapter_for() never returns a live adapter
            reason = "Not executed: live automation requires Ryder's approval."
        d["execution"] = {"status": "not_executed", "reason": reason, "at": store.now_iso(), "adapter": adapter.name}
        store.write(tid, "drafts.json", ds)
    log_action(tid, d["agent"], d["action"], "not_executed", "bot (" + adapter.name + ")", draft_id=did, reason=reason)
    return d

# ---------------- background worker + automation tick ----------------
_started = [False]

def run_pending_all():
    for tid in store.list_tids():
        for j in _jobs(tid):
            if j["status"] == "queued":
                run_job(tid, j["id"])

def automation_tick():
    """Categories toggled ON may queue their own dry-run jobs (at most one per category per 24 h). Only pricing (reads the
    store's own inventory) and demo-store leads can run without typed input. Output is still drafts awaiting approval."""
    for tid in store.list_tids():
        s = settings(tid)["automation"]; t = store.tenant(tid) or {}
        for cat, on in s.items():
            if not on or cat not in ("pricing", "leads") or (cat == "leads" and not t.get("demo")):
                continue
            recent = [j for j in _jobs(tid) if j["category"] == cat and j.get("trigger") == "automation"]
            if recent:
                try:
                    if datetime.datetime.fromisoformat(recent[-1]["created_at"]) > datetime.datetime.now().astimezone() - datetime.timedelta(hours=24):
                        continue
                except ValueError:
                    pass
            try: enqueue(tid, cat, {}, "automation (toggle ON)", trigger="automation")
            except WErr: pass

def start():
    if _started[0]: return
    _started[0] = True
    def loop():
        while True:
            try:
                tid, jid = q.get(timeout=30)
                run_job(tid, jid)
            except queue.Empty:
                try:
                    run_pending_all(); automation_tick()
                except Exception:
                    traceback.print_exc()
            except Exception:
                traceback.print_exc()
    threading.Thread(target=loop, daemon=True, name="wl-workers").start()
