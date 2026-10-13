"""Follow-up cadence that runs around the clock (drafting at 3 AM is fine; delivery still waits for approval and the send window).
Stops or pauses when the customer replies, opts out, books, buys or is lost. Caps prevent loops: max touches per lead,
minimum gap between touches, one open follow-up draft per lead at a time, and a per-store daily drafting cap."""
import json, datetime
from .. import db, config, drafter, timeutil
from ..security import new_id
from . import model

STOP_LIFECYCLE = {"appointment_set", "appointment_confirmed", "showroom_visit", "sold", "lost", "do_not_contact"}
EXTRA = {14: ("Checking in on the {v}", "Hi {first},\n\nIt's been a couple of weeks since you asked about the {v}. Are you still shopping? If the timing changed, reply with when you'd like to hear from us, or reply \"unsubscribe\" and we'll stop.\n\n{sig}"),
         30: ("Still looking for a vehicle?", "Hi {first},\n\nA while back you asked us about the {v}. If you're still looking, I'm happy to send what we have in stock today, taken from our website. If not, no reply is needed.\n\n{sig}")}

def now():
    return config.now()

def schedule(tid, lid, dry=False):
    s = model.settings(tid)
    days = [d for d in s["caps"]["cadence_days"] if isinstance(d, int) and 0 < d <= 90][: int(s["caps"]["cadence_max_touches"])]
    r = db.one("SELECT created_at, lifecycle, is_test FROM leads WHERE id=? AND tenant_id=?", (lid, tid))
    if r and r["is_test"]:
        return {"scheduled": 0, "note": "test lead: no cadence"}
    if not r or r["lifecycle"] in STOP_LIFECYCLE:
        return {"scheduled": 0, "note": "lead is closed or Do Not Contact"}
    t = db.one("SELECT timezone FROM tenants WHERE id=?", (tid,))
    base = timeutil.local(r["created_at"], t["timezone"] if t else config.DEFAULT_TZ)
    n = 0
    for i, d in enumerate(days, 1):
        due = (base + datetime.timedelta(days=d)).replace(hour=10, minute=0, second=0, microsecond=0).timestamp()
        if not dry:
            n += db.run("INSERT OR IGNORE INTO cadence_steps(id,tenant_id,lead_id,step,due_at) VALUES(?,?,?,?,?)", (new_id("c_"), tid, lid, d, due)).rowcount
        else:
            n += 1
    return {"scheduled": n, "days": days, "note": "Each step drafts into the approval queue when due; nothing is sent automatically."}

def pause(tid, lid, why, dry=False):
    if dry:
        return {"paused": 0}
    n = db.run("UPDATE cadence_steps SET status='paused', why=? WHERE lead_id=? AND tenant_id=? AND status='scheduled'", (why, lid, tid)).rowcount
    db.run("UPDATE drafts SET status='cancelled', hold_reason=?, updated_at=? WHERE lead_id=? AND tenant_id=? AND kind IN ('cadence','reactivation') AND status IN ('pending','approved','scheduled')",
           ("cadence paused: " + why, now(), lid, tid))
    return {"paused": n}

def stop(tid, lid, why):
    db.run("UPDATE cadence_steps SET status='stopped', why=? WHERE lead_id=? AND tenant_id=? AND status IN ('scheduled','paused')", (why, lid, tid))

def resume(tid, lid, actor, ip=None):
    n = db.run("UPDATE cadence_steps SET status='scheduled', why=NULL WHERE lead_id=? AND tenant_id=? AND status='paused' AND due_at>?", (lid, tid, now())).rowcount
    db.audit(tid, actor, "cadence.resumed", "lead", lid, {"steps": n}, ip)
    return n

def _blocked(tid, lead, s, kind="cadence"):
    stop_set = STOP_LIFECYCLE - ({"lost"} if kind == "reactivation" else set())
    if lead["stopped"] or lead["lifecycle"] in stop_set:
        return "stop", f"lead is {lead['lifecycle']}"
    if model.suppressed(tid, lead["email"], lead["phone"]):
        return "stop", "contact is on the suppression list"
    if lead["last_inbound_at"] and db.one("SELECT 1 FROM cadence_steps WHERE lead_id=? AND status='paused'", (lead["id"],)):
        return "pause", "customer replied"
    if not lead["email"]:
        return "skip", "no email address (texts need documented consent and a connected provider)"
    if db.one("SELECT 1 FROM drafts WHERE lead_id=? AND tenant_id=? AND kind IN ('cadence','reactivation') AND status IN ('pending','held_consent')", (lead["id"], tid)):
        return "skip", "a follow-up draft for this lead is still waiting for approval (one open draft per lead)"
    if kind == "cadence" and not lead["first_approved_at"] and db.one("SELECT 1 FROM drafts WHERE lead_id=? AND tenant_id=? AND kind='first_reply' AND status IN ('pending','held_consent')", (lead["id"], tid)):
        return "skip", "the first reply is still waiting for approval"
    touches = db.one("SELECT COUNT(*) n FROM drafts WHERE lead_id=? AND tenant_id=? AND kind IN ('cadence','reactivation')", (lead["id"], tid))["n"]
    if touches >= int(s["caps"]["cadence_max_touches"]):
        return "stop", f"cap reached: {touches} follow-up drafts for this lead"
    last = db.one("SELECT MAX(created_at) m FROM drafts WHERE lead_id=? AND tenant_id=? AND kind IN ('cadence','reactivation')", (lead["id"], tid))["m"]
    if last and now() - last < float(s["caps"]["cadence_min_gap_hours"]) * 3600:
        return "skip", "minimum gap between follow-ups not reached"
    today = db.one("SELECT COUNT(*) n FROM drafts WHERE tenant_id=? AND kind IN ('cadence','reactivation') AND created_at>?", (tid, now() - 86400))["n"]
    if today >= int(s["caps"]["tenant_drafts_per_day"]):
        return "defer", "store's daily follow-up drafting cap reached"
    return None, None

def draft_step(tid, lid, day, dry=False, kind="cadence"):
    from .. import service
    lead = db.one("SELECT * FROM leads WHERE id=? AND tenant_id=?", (lid, tid))
    if not lead:
        raise LookupError("lead not found")
    s = model.settings(tid)
    cat = "reactivation" if kind == "reactivation" else "follow_up"
    if not s["tiers"][cat]["ai_draft"] or s["tiers"][cat]["human_only"]:
        return {"drafted": 0, "note": "AI drafting is off for " + cat}
    blk, why = _blocked(tid, lead, s, kind)
    if blk:
        return {"drafted": 0, "blocked": blk, "note": why}
    if dry:
        return {"drafted": 0, "note": "dry run: would draft"}
    t = service.tenant_row(tid)
    lv = service.lead_view(lead)
    facts = drafter.unit_facts(t, lv)
    if day in drafter.FOLLOW:
        d = drafter.template_followup(t, lv, facts, day)
    else:
        sub, body = EXTRA[14 if day < 30 else 30]
        v = drafter.vehicle_label(lv, facts)
        d = {"subject": sub.format(v=v), "body": body.format(first=lv.get("first") or "there", v=v, sig=drafter.signature(t))}
    did = new_id("d_")
    t0 = now()
    with db.tx() as c:
        c.execute("""INSERT INTO drafts(id,tenant_id,lead_id,kind,day,channel,to_addr,subject,body,orig_body,status,drafter,facts,created_at,updated_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (did, tid, lid, kind, day, "email", lead["email"], d["subject"], d["body"], d["body"], "pending",
                                                               "template", json.dumps(facts), t0, t0))
        db.audit(tid, None, "draft.created", "lead", lid, {"kind": kind, "day": day})
        db.bump(tid)
    return {"drafted": 1, "draft_id": did}

def tick(limit=200):
    """Runs every scheduler tick (24/7). Draft due steps; flag At Risk and Reactivation candidates."""
    out = {"drafted": 0, "skipped": 0, "stopped": 0, "at_risk": 0, "stale_events": 0}
    for st in db.all_("SELECT * FROM cadence_steps WHERE status='scheduled' AND due_at<=? ORDER BY due_at LIMIT ?", (now(), limit)):
        if model.killed(st["tenant_id"]):
            continue
        if st["due_at"] < now() - 48 * 3600:        # never fire stale steps late (e.g. after downtime or a long kill-switch hold)
            db.run("UPDATE cadence_steps SET status='skipped', why='missed: more than 48 h overdue, not drafted late' WHERE id=?", (st["id"],)); out["skipped"] += 1
            continue
        try:
            res = draft_step(st["tenant_id"], st["lead_id"], st["step"])
        except LookupError:
            db.run("UPDATE cadence_steps SET status='stopped', why='lead gone' WHERE id=?", (st["id"],)); continue
        if res.get("drafted"):
            db.run("UPDATE cadence_steps SET status='drafted', draft_id=? WHERE id=?", (res["draft_id"], st["id"])); out["drafted"] += 1
        elif res.get("blocked") in ("stop",):
            stop(st["tenant_id"], st["lead_id"], res["note"]); out["stopped"] += 1
        elif res.get("blocked") == "pause":
            db.run("UPDATE cadence_steps SET status='paused', why=? WHERE id=?", (res["note"], st["id"]))
        elif res.get("blocked") == "defer":
            db.run("UPDATE cadence_steps SET due_at=? WHERE id=?", (now() + 3600, st["id"]))
        else:
            db.run("UPDATE cadence_steps SET status='skipped', why=? WHERE id=?", (res.get("note"), st["id"])); out["skipped"] += 1
    from . import automation
    for t in db.all_("SELECT tenant_id, caps FROM bdc_settings"):
        if model.killed(t["tenant_id"]):
            continue
        caps = {**model.DEFAULT_CAPS, **(db.jl(t["caps"], {}) or {})}
        # At Risk: new/hot lead with no outbound message and no approved reply after N minutes (ACTUAL timestamps)
        for r in db.all_("""SELECT id FROM leads l WHERE tenant_id=? AND lifecycle IN ('new','hot') AND is_test=0 AND created_at<?
                            AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.lead_id=l.id AND m.direction='out') AND first_approved_at IS NULL LIMIT 200""",
                         (t["tenant_id"], now() - caps["at_risk_minutes"] * 60)):
            if model.set_lifecycle(t["tenant_id"], r["id"], "at_risk", None, f"no approved reply within {caps['at_risk_minutes']} min"):
                db.run("UPDATE leads SET next_action=? WHERE id=?", ("At risk: approve or write the first reply now", r["id"])); out["at_risk"] += 1
        for r in db.all_("""SELECT id FROM leads WHERE tenant_id=? AND lifecycle IN ('working','at_risk','lost') AND is_test=0 AND stopped IS NULL
                            AND COALESCE(last_inbound_at, last_contact_at, created_at)<? LIMIT 100""", (t["tenant_id"], now() - caps["reactivation_days"] * 86400)):
            lc = db.one("SELECT lifecycle FROM leads WHERE id=?", (r["id"],))["lifecycle"]
            if lc in ("working", "at_risk"):
                model.set_lifecycle(t["tenant_id"], r["id"], "reactivation", None, f"quiet {caps['reactivation_days']}+ days")
            _, created = automation.emit(t["tenant_id"], "lead.stale", {"lead_id": r["id"]}, f"lead.stale:{r['id']}:{int(now() // (30 * 86400))}")
            out["stale_events"] += int(created)
    return out
