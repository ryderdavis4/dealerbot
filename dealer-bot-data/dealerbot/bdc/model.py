"""Normalized lead model, lifecycle statuses (configurable, CRM-mappable), per-tenant BDC settings (kill switch, permission tiers,
caps, showroom hours), opt-out suppression and safe duplicate merges."""
import json, hashlib, re
from .. import db, config

LIFECYCLE = [("new", "New"), ("hot", "Hot"), ("working", "Working"), ("appointment_set", "Appointment Set"),
             ("appointment_confirmed", "Appointment Confirmed"), ("showroom_visit", "Showroom Visit"), ("sold", "Sold"), ("lost", "Lost"),
             ("at_risk", "At Risk"), ("reactivation", "Reactivation"), ("do_not_contact", "Do Not Contact")]
LKEYS = [k for k, _ in LIFECYCLE]
LOCKED = {"new", "do_not_contact"}               # always enabled (intake and compliance depend on them)
TERMINAL = {"sold", "lost", "do_not_contact"}
CRMS = ["vinsolutions", "tekion", "vauto", "dealersocket", "elead_cdk", "generic"]

# permission tiers per message category. Draft & Approval Mode: only AI drafting starts ON.
CATEGORIES = [("first_response", "First response to a new lead"), ("follow_up", "Follow-up cadence"), ("appointment", "Appointment proposal / confirmation"),
              ("pricing_question", "Price questions"), ("financing", "Financing / credit"), ("trade_in", "Trade-in value"),
              ("complaint", "Complaints and upset customers"), ("reactivation", "Reactivation of old leads")]
TIERS = [("ai_draft", "AI drafting (into the approval queue)"), ("manager_approved_send", "Manager-approved auto-send"),
         ("rule_based_send", "Rule-based auto-send (no per-message approval)"), ("human_only", "Human-only (AI does not draft)"),
         ("escalation", "Escalate to a manager")]
DEFAULT_CAPS = {"cadence_max_touches": 5, "cadence_min_gap_hours": 20, "cadence_days": [1, 3, 7, 14, 30], "tenant_drafts_per_day": 300,
                "at_risk_minutes": 15, "reactivation_days": 30}

def now():
    return config.now()

def default_tiers():
    return {c: {t: (t == "ai_draft") for t, _ in TIERS} for c, _ in CATEGORIES}

def default_status_map():
    return {"statuses": [{"key": k, "label": l, "enabled": True} for k, l in LIFECYCLE],
            "crm_map": {crm: {k: "" for k in LKEYS} for crm in CRMS},
            "note": "CRM status names are blank until your CRM admin confirms them (UNVERIFIED until a real sync test passes). Nothing is synced today."}

def settings(tid):
    r = db.one("SELECT * FROM bdc_settings WHERE tenant_id=?", (tid,))
    if not r:
        db.run("INSERT OR IGNORE INTO bdc_settings(tenant_id,tiers,status_map,caps,updated_at) VALUES(?,?,?,?,?)",
               (tid, json.dumps(default_tiers()), json.dumps(default_status_map()), json.dumps(DEFAULT_CAPS), now()))
        r = db.one("SELECT * FROM bdc_settings WHERE tenant_id=?", (tid,))
    tiers = default_tiers(); tiers.update({k: {**tiers.get(k, {}), **v} for k, v in (db.jl(r["tiers"], {}) or {}).items() if k in tiers})
    caps = dict(DEFAULT_CAPS); caps.update(db.jl(r["caps"], {}) or {})
    sm = db.jl(r["status_map"], {}) or default_status_map()
    return {"kill_switch": bool(r["kill_switch"]) or global_kill(), "tenant_kill": bool(r["kill_switch"]), "global_kill": global_kill(),
            "kill_reason": r["kill_reason"], "kill_by": r["kill_by"], "kill_at": r["kill_at"], "tiers": tiers, "status_map": sm,
            "showroom_hours": db.jl(r["showroom_hours"], {}) or {}, "caps": caps, "updated_at": r["updated_at"], "updated_by": r["updated_by"]}

def global_kill():
    return config.env_bool("DEALERBOT_BDC_KILL_SWITCH", False)

def killed(tid):
    if global_kill():
        return True
    r = db.one("SELECT kill_switch FROM bdc_settings WHERE tenant_id=?", (tid,))
    return bool(r and r["kill_switch"])

def set_kill(tid, on, actor, reason, ip=None):
    settings(tid)
    with db.tx() as c:
        c.execute("UPDATE bdc_settings SET kill_switch=?, kill_reason=?, kill_by=?, kill_at=?, updated_at=?, updated_by=? WHERE tenant_id=?",
                  (1 if on else 0, reason, actor, now(), now(), actor, tid))
        db.audit(tid, actor, "bdc.kill_switch." + ("on" if on else "off"), "tenant", tid, {"reason": reason}, ip)
        db.bump(tid)

def set_tier(tid, category, tier, on, actor, ip=None):
    from . import comms
    if category not in dict(CATEGORIES) or tier not in dict(TIERS):
        raise ValueError("unknown category or tier")
    if on and tier in ("manager_approved_send", "rule_based_send"):
        st = comms.status()
        if not any(v["state"] == "connected" for v in st.values()):
            raise PermissionError("Not connected: no email, SMS or voice provider is connected, so auto-send tiers stay OFF. Connect and test a provider first.")
        if tier == "rule_based_send":
            raise PermissionError("Rule-based auto-send stays OFF in Draft & Approval Mode. It needs a written sign-off and a passed end-to-end provider test.")
    s = settings(tid)
    s["tiers"][category][tier] = bool(on)
    with db.tx() as c:
        c.execute("UPDATE bdc_settings SET tiers=?, updated_at=?, updated_by=? WHERE tenant_id=?", (json.dumps(s["tiers"]), now(), actor, tid))
        db.audit(tid, actor, "bdc.tier", "tenant", tid, {"category": category, "tier": tier, "on": bool(on)}, ip)
    return s["tiers"]

def set_status_map(tid, body, actor, ip=None):
    s = settings(tid); sm = s["status_map"]
    errs = []
    for st in body.get("statuses") or []:
        k = st.get("key")
        if k not in LKEYS: errs.append(f"unknown status {k!r}"); continue
        row = next(x for x in sm["statuses"] if x["key"] == k)
        if "label" in st:
            lab = str(st["label"] or "").strip()
            if not (1 <= len(lab) <= 40) or re.search(r"[<>]", lab): errs.append(f"{k}: label 1-40 chars, no < >")
            else: row["label"] = lab
        if "enabled" in st:
            if k in LOCKED and not st["enabled"]: errs.append(f"{k} cannot be disabled")
            else: row["enabled"] = bool(st["enabled"])
    for crm, m in (body.get("crm_map") or {}).items():
        if crm not in CRMS: errs.append(f"unknown CRM {crm!r}"); continue
        for k, v in (m or {}).items():
            if k not in LKEYS: errs.append(f"{crm}: unknown status {k!r}"); continue
            v = str(v or "").strip()
            if len(v) > 60 or re.search(r"[<>\x00-\x1f]", v): errs.append(f"{crm}.{k}: up to 60 plain characters"); continue
            sm["crm_map"].setdefault(crm, {})[k] = v
    if errs:
        raise ValueError("; ".join(errs[:10]))
    with db.tx() as c:
        c.execute("UPDATE bdc_settings SET status_map=?, updated_at=?, updated_by=? WHERE tenant_id=?", (json.dumps(sm), now(), actor, tid))
        db.audit(tid, actor, "bdc.status_map", "tenant", tid, {"changed": True}, ip)
    return sm

def set_showroom_hours(tid, hours, actor, ip=None):
    """USER INPUT: {"mon": [9, 20], ..., "sun": null}. Used only to PROPOSE appointment times; a salesperson confirms."""
    out = {}
    for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun"):
        v = (hours or {}).get(d)
        if v is None: out[d] = None; continue
        if not (isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) for x in v) and 0 <= v[0] < v[1] <= 24):
            raise ValueError(f"{d}: [open_hour, close_hour] between 0 and 24, or null for closed")
        out[d] = v
    settings(tid)
    db.run("UPDATE bdc_settings SET showroom_hours=?, updated_at=?, updated_by=? WHERE tenant_id=?", (json.dumps(out), now(), actor, tid))
    db.audit(tid, actor, "bdc.showroom_hours", "tenant", tid, out, ip)
    return out

# ---- suppression (opt-outs survive new leads, re-imports and duplicates) ----
def _sha(v):
    return hashlib.sha256(("dbx-supp:" + (v or "").strip().lower()).encode()).hexdigest()

def suppress(tid, email=None, phone=None, reason="opt-out"):
    for kind, v in (("email", email), ("phone", phone)):
        if v:
            db.run("INSERT OR IGNORE INTO suppression(tenant_id,kind,value_sha,reason,at) VALUES(?,?,?,?,?)", (tid, kind, _sha(v), reason[:120], now()))

def suppressed(tid, email=None, phone=None):
    for kind, v in (("email", email), ("phone", phone)):
        if v and db.one("SELECT 1 FROM suppression WHERE tenant_id=? AND kind=? AND value_sha=?", (tid, kind, _sha(v))):
            return kind
    return None

def suppression_count(tid):
    return db.one("SELECT COUNT(*) n FROM suppression WHERE tenant_id=?", (tid,))["n"]

# ---- lifecycle ----
def set_lifecycle(tid, lid, new, actor=None, why="", ip=None, c=None):
    if new not in LKEYS:
        raise ValueError("unknown lifecycle status")
    r = db.one("SELECT lifecycle, stopped FROM leads WHERE id=? AND tenant_id=?", (lid, tid))
    if not r:
        raise LookupError("lead not found")
    if r["lifecycle"] == "do_not_contact" and new != "do_not_contact":
        raise PermissionError("This customer is Do Not Contact. That can only change if the customer opts back in, recorded by a manager.")
    if r["lifecycle"] == new:
        return False
    db.run("UPDATE leads SET lifecycle=?, updated_at=? WHERE id=? AND tenant_id=?", (new, now(), lid, tid))
    db.audit(tid, actor, "lead.lifecycle", "lead", lid, {"from": r["lifecycle"], "to": new, "why": why}, ip)
    db.bump(tid)
    return True

def safe_merge(tid, lid, incoming, channel, actor=None, ip=None):
    """Duplicate arrived: fill only EMPTY fields, never overwrite contact data or consent; keep the new comment as an inbound
    message so the conversation history is complete. Returns the list of fields filled."""
    r = db.one("SELECT * FROM leads WHERE id=? AND tenant_id=?", (lid, tid))
    if not r:
        return []
    filled, sets, args = [], [], []
    for f in ("first", "last", "email", "phone", "timeframe", "trade"):
        if not r[f] and incoming.get(f):
            sets.append(f"{f}=?"); args.append(incoming[f]); filled.append(f)
    veh = db.jl(r["vehicle"], {}) or {}
    for k, v in (incoming.get("vehicle") or {}).items():
        if v and not veh.get(k):
            veh[k] = v; filled.append("vehicle." + k)
    if any(f.startswith("vehicle.") for f in filled):
        sets.append("vehicle=?"); args.append(json.dumps(veh))
    sets.append("merged_count=merged_count+1"); sets.append("updated_at=?"); args.append(now())
    with db.tx() as c:
        c.execute(f"UPDATE leads SET {', '.join(sets)} WHERE id=? AND tenant_id=?", (*args, lid, tid))
        if (incoming.get("comments") or "").strip() and incoming["comments"].strip() != (r["comments"] or "").strip():
            from ..security import new_id
            c.execute("INSERT INTO messages(id,tenant_id,lead_id,direction,channel,body,at,is_test) VALUES(?,?,?,?,?,?,?,?)",
                      (new_id("m_"), tid, lid, "in", "lead:" + channel, incoming["comments"][:4000], now(), r["is_test"]))
        db.audit(tid, actor, "lead.merged", "lead", lid, {"filled": filled, "channel": channel, "source": incoming.get("source")}, ip)
    return filled

def record(r, msgs=None):
    """The normalized lead record (what the CRM dashboard and the agents read)."""
    return {"id": r["id"], "identity": {"first": r["first"], "last": r["last"]}, "contact": {"email": r["email"], "phone": r["phone"]},
            "source": r["source"], "channel_in": r["channel_in"], "external_id": r["external_id"], "vehicle": db.jl(r["vehicle"], {}),
            "assigned_to": r["assigned_to"], "created_at": r["created_at"], "last_contact_at": r["last_contact_at"], "last_inbound_at": r["last_inbound_at"],
            "conversation": msgs if msgs is not None else None,
            "consent": {"sms": bool(r["sms_consent"]), "sms_source": r["sms_consent_source"], "sms_at": r["sms_consent_at"], "email": r["email_consent"],
                        "opted_out": r["stopped"] == "opt_out", "do_not_contact": r["lifecycle"] == "do_not_contact"},
            "preferences": db.jl(r["preferences"], {}), "lang": r["lang"], "status": r["lifecycle"], "workflow_status": r["status"],
            "priority": r["priority"], "priority_reasons": db.jl(r["priority_reasons"], []), "escalation": r["escalation"],
            "flags": db.jl(r["flags"], []), "next_action": r["next_action"], "next_action_at": r["next_action_at"],
            "comments": r["comments"], "timeframe": r["timeframe"], "trade": r["trade"], "is_test": bool(r["is_test"]), "merged_count": r["merged_count"]}

def log_sync(tid, direction, system, kind, ok, count=0, errors=None, detail=None):
    db.run("INSERT INTO sync_log(tenant_id,at,direction,system,kind,ok,count,errors,detail) VALUES(?,?,?,?,?,?,?,?,?)",
           (tid, now(), direction, system, kind, 1 if ok else 0, count, json.dumps((errors or [])[:50]), json.dumps(detail or {})))
