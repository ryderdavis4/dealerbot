"""Event-driven automation engine. Events (lead.created, lead.replied, lead.stale, ...) are stored with an idempotency key,
then every Active (or Testing = dry-run) rule whose trigger matches runs its actions. Guarantees:
- idempotency: one event per (tenant, idem_key); a rule never re-runs successfully on the same event; every action is itself idempotent
- retries with exponential backoff up to max_attempts; then the run is Failed, and 3 consecutive failures flip the rule to Failed
- per-rule hourly rate limit (events wait, never dropped)
- kill switch: while engaged, events are HELD (not lost) and no action runs; releasing it re-queues them
- every run is recorded (automation_runs) with its steps
Actions only draft into the manager approval queue, score, assign, schedule cadence steps or escalate. None of them sends."""
import json, time, traceback
from .. import db, config
from ..security import new_id
from ..logs import log
from . import model, agent

STATUSES = ("Draft", "Testing", "Active", "Paused", "Failed")
TRIGGERS = ("lead.created", "lead.replied", "lead.stale", "appointment.created")
BUILTIN = [
    {"builtin": "new_lead", "name": "New lead: screen, prioritize, assign, draft reply, propose appointment, start cadence", "trigger": "lead.created",
     "actions": ["screen", "score", "assign", "draft_first_reply", "propose_appointment", "schedule_cadence"], "status": "Active"},
    {"builtin": "customer_replied", "name": "Customer replied: pause cadence, mark Working, screen the reply, hand to a person", "trigger": "lead.replied",
     "actions": ["pause_cadence", "screen_reply", "handoff"], "status": "Active"},
    {"builtin": "reactivation", "name": "Reactivation: draft a check-in for leads quiet 30+ days (approval required)", "trigger": "lead.stale",
     "actions": ["draft_reactivation"], "status": "Draft"},
]

class Retryable(Exception):
    pass

def now():
    return config.now()

def ensure_rules(tid):
    t0 = now()
    for b in BUILTIN:
        db.run("""INSERT OR IGNORE INTO automation_rules(id,tenant_id,name,trigger,actions,status,builtin,created_at,updated_at,updated_by)
                  VALUES(?,?,?,?,?,?,?,?,?,?)""", (new_id("r_"), tid, b["name"], b["trigger"], json.dumps(b["actions"]), b["status"], b["builtin"], t0, t0, "system"))

def rules(tid):
    ensure_rules(tid)
    out = []
    for r in db.all_("SELECT * FROM automation_rules WHERE tenant_id=? ORDER BY created_at, builtin", (tid,)):
        last = db.one("SELECT status, started_at FROM automation_runs WHERE rule_id=? ORDER BY started_at DESC LIMIT 1", (r["id"],))
        cnt = {x["status"]: x["n"] for x in db.all_("SELECT status, COUNT(*) n FROM automation_runs WHERE rule_id=? AND started_at>? GROUP BY status", (r["id"], now() - 7 * 86400))}
        out.append({"id": r["id"], "name": r["name"], "trigger": r["trigger"], "actions": db.jl(r["actions"], []), "status": r["status"],
                    "rate_per_hour": r["rate_per_hour"], "max_attempts": r["max_attempts"], "consecutive_failures": r["consecutive_failures"],
                    "builtin": r["builtin"], "updated_at": r["updated_at"], "updated_by": r["updated_by"],
                    "last_run": dict(last) if last else None, "runs_7d": cnt})
    return out

def set_rule_status(tid, rid, status, actor, ip=None):
    if status not in STATUSES or status == "Failed":
        raise ValueError("status must be Draft, Testing, Active or Paused (Failed is set by the engine)")
    r = db.one("SELECT * FROM automation_rules WHERE id=? AND tenant_id=?", (rid, tid))
    if not r:
        raise LookupError("rule not found")
    with db.tx() as c:
        c.execute("UPDATE automation_rules SET status=?, consecutive_failures=CASE WHEN ?='Active' THEN 0 ELSE consecutive_failures END, updated_at=?, updated_by=? WHERE id=?",
                  (status, status, now(), actor, rid))
        db.audit(tid, actor, "automation.rule_status", "rule", rid, {"from": r["status"], "to": status}, ip)
    return status

# ---------------------------------------------------------------- events
def emit(tid, etype, payload, idem_key, process=True):
    """Store an event once (idempotent on idem_key). Returns (event_id, created)."""
    ensure_rules(tid)
    eid = new_id("e_")
    t0 = now()
    cur = db.run("INSERT OR IGNORE INTO events(id,tenant_id,type,payload,idem_key,created_at,status,next_at) VALUES(?,?,?,?,?,?,?,?)",
                 (eid, tid, etype, json.dumps(payload), idem_key[:200], t0, "held" if model.killed(tid) else "queued", t0))
    if cur.rowcount != 1:
        r = db.one("SELECT id FROM events WHERE tenant_id=? AND idem_key=?", (tid, idem_key[:200]))
        return r["id"], False
    if process:
        try: process_event(eid)
        except Exception: log("bdc_process_error", event=eid, trace=traceback.format_exc()[-600:])
    return eid, True

def release_held(tid):
    return db.run("UPDATE events SET status='queued', next_at=? WHERE tenant_id=? AND status='held'", (now(), tid)).rowcount

def _claim(eid):
    return db.run("UPDATE events SET status='running' WHERE id=? AND status IN ('queued','retry') AND next_at<=?", (eid, now() + 0.001)).rowcount == 1

def process_event(eid):
    e = db.one("SELECT * FROM events WHERE id=?", (eid,))
    if not e:
        return None
    tid = e["tenant_id"]
    if model.killed(tid):
        db.run("UPDATE events SET status='held', last_error=? WHERE id=? AND status IN ('queued','retry')", ("kill switch engaged", eid))
        return "held"
    if not _claim(eid):
        return "busy"
    attempt = e["attempts"] + 1
    payload = db.jl(e["payload"], {})
    failed, deferred, maxa = [], False, 1
    for r in db.all_("SELECT * FROM automation_rules WHERE tenant_id=? AND trigger=? AND status IN ('Active','Testing') ORDER BY created_at", (tid, e["type"])):
        if db.one("SELECT 1 FROM automation_runs WHERE rule_id=? AND event_id=? AND status IN ('succeeded','dry_run')", (r["id"], eid)):
            continue                                                   # idempotent: never twice
        recent = db.one("SELECT COUNT(*) n FROM automation_runs WHERE rule_id=? AND started_at>? AND status IN ('succeeded','dry_run','failed','retry_scheduled')",
                        (r["id"], now() - 3600))["n"]
        if recent >= r["rate_per_hour"]:
            deferred = True; continue
        maxa = max(maxa, r["max_attempts"])
        dry = r["status"] == "Testing"
        rid = new_id("x_"); t0 = now(); steps = []
        db.run("INSERT INTO automation_runs(id,tenant_id,rule_id,event_id,attempt,status,dry_run,started_at) VALUES(?,?,?,?,?,?,?,?)",
               (rid, tid, r["id"], eid, attempt, "running", 1 if dry else 0, t0))
        try:
            for a in db.jl(r["actions"], []):
                if model.killed(tid):
                    raise Retryable("kill switch engaged mid-run")
                fn = ACTIONS.get(a)
                if not fn:
                    raise ValueError(f"unknown action {a}")
                steps.append({"action": a, **(fn(tid, payload, dry) or {})})
            st = "dry_run" if dry else "succeeded"
            db.run("UPDATE automation_runs SET status=?, finished_at=?, steps=? WHERE id=?", (st, now(), json.dumps(steps, default=str), rid))
            db.run("UPDATE automation_rules SET consecutive_failures=0 WHERE id=?", (r["id"],))
        except Exception as ex:
            err = f"{type(ex).__name__}: {ex}"[:300]
            last = attempt >= r["max_attempts"]
            db.run("UPDATE automation_runs SET status=?, finished_at=?, steps=?, error=? WHERE id=?",
                   ("failed" if last else "retry_scheduled", now(), json.dumps(steps, default=str), err, rid))
            failed.append(err)
            if last:
                cf = r["consecutive_failures"] + 1
                db.run("UPDATE automation_rules SET consecutive_failures=?, status=CASE WHEN ?>=3 THEN 'Failed' ELSE status END, updated_at=? WHERE id=?", (cf, cf, now(), r["id"]))
                if cf >= 3:
                    db.audit(tid, None, "automation.rule_failed", "rule", r["id"], {"error": err})
    if failed and attempt < maxa:
        db.run("UPDATE events SET status='retry', attempts=?, next_at=?, last_error=? WHERE id=?", (attempt, now() + 30 * (2 ** attempt), failed[0], eid))
        return "retry"
    if deferred:
        db.run("UPDATE events SET status='queued', attempts=?, next_at=?, last_error=? WHERE id=?", (attempt if failed else e["attempts"], now() + 300, "rate limited: waiting", eid))
        return "deferred"
    db.run("UPDATE events SET status=?, attempts=?, done_at=?, last_error=? WHERE id=?", ("failed" if failed else "done", attempt, now(), failed[0] if failed else None, eid))
    return "failed" if failed else "done"

def process_due(limit=100):
    n = 0
    for r in db.all_("SELECT id FROM events WHERE status IN ('queued','retry') AND next_at<=? ORDER BY next_at LIMIT ?", (now(), limit)):
        process_event(r["id"]); n += 1
    return n

def runs(tid, limit=50):
    out = []
    for r in db.all_("""SELECT x.*, r.name rule_name, e.type etype, e.payload FROM automation_runs x JOIN automation_rules r ON r.id=x.rule_id
                        JOIN events e ON e.id=x.event_id WHERE x.tenant_id=? ORDER BY x.started_at DESC LIMIT ?""", (tid, limit)):
        out.append({"id": r["id"], "rule": r["rule_name"], "rule_id": r["rule_id"], "event": r["etype"], "lead_id": (db.jl(r["payload"], {}) or {}).get("lead_id"),
                    "attempt": r["attempt"], "status": r["status"], "dry_run": bool(r["dry_run"]), "started_at": r["started_at"],
                    "finished_at": r["finished_at"], "steps": db.jl(r["steps"], []), "error": r["error"]})
    return out

# ---------------------------------------------------------------- actions (idempotent; none of them sends anything)
def _ctx(tid, payload):
    from .. import service
    t = service.tenant_row(tid)
    r = db.one("SELECT * FROM leads WHERE id=? AND tenant_id=?", (payload.get("lead_id"), tid))
    if not t or not r:
        raise LookupError("lead not found")
    return service, t, r

def _upd(tid, lid, dry, **kv):
    if dry or not kv:
        return
    sets = ", ".join(f"{k}=?" for k in kv)
    db.run(f"UPDATE leads SET {sets}, updated_at=? WHERE id=? AND tenant_id=?", (*kv.values(), now(), lid, tid))

def a_screen(tid, p, dry):
    service, t, r = _ctx(tid, p)
    lead = service.lead_view(r)
    c = agent.classify(lead)
    flags = sorted(set(db.jl(r["flags"], []) + c["flags"]))
    kv = {"flags": json.dumps(flags)}
    if c["escalate"]:
        kv["escalation"] = c["escalate"]
    _upd(tid, r["id"], dry, **kv)
    if c["escalate"] and not dry:
        db.audit(tid, None, "lead.escalated", "lead", r["id"], {"why": c["escalate"]})
    return {"categories": c["categories"], "escalate": c["escalate"], "flags": c["flags"]}

def a_score(tid, p, dry):
    service, t, r = _ctx(tid, p)
    lead = service.lead_view(r)
    facts = agent.verified_facts(t, lead)
    score, why, c = agent.priority({**lead, "created_at": r["created_at"]}, facts)
    _upd(tid, r["id"], dry, priority=score, priority_reasons=json.dumps(why))
    if score >= 70 and r["lifecycle"] == "new" and not dry:
        model.set_lifecycle(tid, r["id"], "hot", None, f"priority {score} >= 70")
    return {"priority": score, "hot": score >= 70}

def a_assign(tid, p, dry):
    service, t, r = _ctx(tid, p)
    if r["assigned_to"]:
        return {"assigned_to": r["assigned_to"], "note": "already assigned"}
    uid, name = agent.pick_assignee(tid)
    if not uid:
        _upd(tid, r["id"], dry, next_action="Assign a salesperson: no Sales Consultant is on this store's team yet")
        return {"assigned_to": None, "note": "no Sales Consultant on the team"}
    _upd(tid, r["id"], dry, assigned_to=uid)
    if not dry: db.audit(tid, None, "lead.assigned", "lead", r["id"], {"to": uid, "rule": "least open leads"})
    return {"assigned_to": uid, "name": name}

def _cat_of(r):
    c = agent.classify({"comments": r["comments"], "trade": r["trade"], "timeframe": r["timeframe"]})
    for k in ("complaint", "financing", "pricing_question", "trade_in"):
        if k in c["categories"]:
            return k, c
    return "first_response", c

def a_draft_first_reply(tid, p, dry):
    service, t, r = _ctx(tid, p)
    if r["stopped"] or r["lifecycle"] == "do_not_contact":
        return {"drafted": 0, "note": "Do Not Contact: nothing drafted"}
    existing = db.all_("SELECT id, body, facts, status FROM drafts WHERE lead_id=? AND tenant_id=? AND kind='first_reply'", (r["id"], tid))
    cat, c = _cat_of(r)
    tiers = model.settings(tid)["tiers"]
    mode, mode_note = agent.mode()
    if tiers[cat]["human_only"] or not tiers["first_response"]["ai_draft"]:
        _upd(tid, r["id"], dry, next_action=f"Reply personally ({dict(model.CATEGORIES)[cat]} is set to human-only / AI drafting off)")
        return {"drafted": 0, "note": "AI drafting is off for this category"}
    ids = [x["id"] for x in existing]
    if not ids and not dry:
        ids = service.make_first_drafts(t, r["id"])
    held = []
    for d in db.all_("SELECT id, body, facts FROM drafts WHERE lead_id=? AND tenant_id=? AND kind='first_reply' AND status='pending'", (r["id"], tid)) if not dry else []:
        probs = agent.guard(d["body"], db.jl(d["facts"], {}))
        why = None
        if probs: why = "Guardrail: " + "; ".join(probs) + ". Edit before approving."
        elif c["escalate"]: why = "Escalated: " + c["escalate"] + ". A manager should answer this one personally or edit the draft."
        if why:
            db.run("UPDATE drafts SET hold_reason=? WHERE id=?", (why, d["id"])); held.append(d["id"])
    return {"drafted": len(ids), "drafter": mode, "note": mode_note, "flagged": len(held), "approval_required": True}

def a_propose_appointment(tid, p, dry):
    service, t, r = _ctx(tid, p)
    if r["lifecycle"] in model.TERMINAL:
        return {"slots": []}
    s = model.settings(tid)
    slots, note = agent.propose_slots(tid, s["showroom_hours"], t["timezone"])
    if r["escalation"]:
        na = "Escalated to a manager: " + r["escalation"]
    elif slots:
        na = "Offer an appointment (proposed, confirm first): " + ", ".join(x.replace("T", " ") for x in slots[:2])
    else:
        na = r["next_action"] or "Approve the drafted reply, then ask for a visit time"
    _upd(tid, r["id"], dry, next_action=na, next_action_at=now())
    return {"slots": slots, "note": note}

def a_schedule_cadence(tid, p, dry):
    from . import cadence
    return cadence.schedule(tid, p.get("lead_id"), dry)

def a_pause_cadence(tid, p, dry):
    from . import cadence
    return cadence.pause(tid, p.get("lead_id"), "customer replied", dry)

def a_screen_reply(tid, p, dry):
    service, t, r = _ctx(tid, p)
    m = db.one("SELECT body FROM messages WHERE lead_id=? AND tenant_id=? AND direction='in' ORDER BY at DESC LIMIT 1", (r["id"], tid))
    c = agent.classify({"comments": m["body"] if m else ""})
    kv = {}
    if c["escalate"]: kv["escalation"] = c["escalate"]
    if c["flags"]: kv["flags"] = json.dumps(sorted(set(db.jl(r["flags"], []) + c["flags"])))
    _upd(tid, r["id"], dry, **kv)
    return {"categories": c["categories"], "escalate": c["escalate"], "flags": c["flags"]}

def a_handoff(tid, p, dry):
    service, t, r = _ctx(tid, p)
    if r["lifecycle"] in ("new", "hot", "at_risk", "reactivation") and not dry:
        model.set_lifecycle(tid, r["id"], "working", None, "customer replied")
    _upd(tid, r["id"], dry, next_action=("Escalated: " + r["escalation"]) if r["escalation"] else "Customer replied: answer personally (the AI does not auto-answer replies)", next_action_at=now())
    return {"next_action": "human reply"}

def a_draft_reactivation(tid, p, dry):
    from . import cadence
    return cadence.draft_step(tid, p.get("lead_id"), 30, dry, kind="reactivation")

ACTIONS = {"screen": a_screen, "score": a_score, "assign": a_assign, "draft_first_reply": a_draft_first_reply, "propose_appointment": a_propose_appointment,
           "schedule_cadence": a_schedule_cadence, "pause_cadence": a_pause_cadence, "screen_reply": a_screen_reply, "handoff": a_handoff,
           "draft_reactivation": a_draft_reactivation}
