"""Actions: drafts that go to the approval queue only (never sent by this module), audit trail, and value tracking.

Nothing here contacts anyone. "Approve" records the dealer's decision. Customer-facing drafts stay as approved drafts inside Dealer
Bot; delivery only ever happens through the platform's own approval+provider pipeline (which is off unless a provider is configured)."""
import os, json, secrets, datetime, re
from .store import Scope, read_json, atomic_write, append_jsonl, read_jsonl, now_iso, lock
from . import leads_src
from .analysis import money, short_ct

KINDS = {"reprice": "Internal repricing suggestion", "lead_match": "Price update to open leads on this unit",
         "lead_followup": "Follow-up to past leads (same model)", "competitor_drop": "Competitor price-drop review"}
STATUSES = ("pending", "approved", "rejected", "superseded")
MAX_BODY = 4000

def _aid():
    return "a_" + secrets.token_hex(8)

def audit(scope, actor, action, entity=None, entity_id=None, detail=None):
    append_jsonl(scope.p("audit.jsonl"), {"at": now_iso(), "actor": actor, "action": action, "entity": entity, "entity_id": entity_id, "detail": detail or {}})

def audit_list(scope, limit=200, entity_id=None):
    a = read_jsonl(scope.p("audit.jsonl"))
    if entity_id:
        a = [x for x in a if x.get("entity_id") == entity_id]
    return list(reversed(a))[:limit]

def _load(scope):
    return read_json(scope.p("actions.json"), {}) or {}

def _save(scope, d):
    atomic_write(scope.p("actions.json"), d)

def list_actions(scope, status=None, vin=None):
    d = _load(scope)
    out = [a for a in d.values() if (not status or a["status"] == status) and (not vin or a.get("vin") == vin)]
    out.sort(key=lambda a: a["created_at"], reverse=True)
    return out

# ---------------------------------------------------------------------------------------------------- drafting
def signature(tenant_name, address=None):
    addr = address or "[STORE POSTAL ADDRESS REQUIRED: add it in Settings before any customer email is sent]"
    return f"The {tenant_name} Internet Sales team\n{addr} · Prefer not to get these emails? Reply \"unsubscribe\"."

def _unit_label(row):
    return f"{row['year']} {row['make']} {row['model']} {row['trim'] or ''}".strip()

def draft_lead_match(row, lead, new_price, tenant_name, address=None):
    first = (lead.get("first") or "there").strip() or "there"
    subj = f"Price update on the {row['model']} {row['trim'] or ''}".strip()
    body = (f"Hi {first},\n\nQuick update on the {_unit_label(row)} (stock {row.get('stock') or 'n/a'}) you asked about: it is now advertised at "
            f"{money(new_price)} at {tenant_name} (advertised price, before tax, title and license).\n\n"
            f"Want me to hold a time for a test drive this week? Just reply with what works.\n\n{signature(tenant_name, address)}")
    return subj, body

def draft_followup(row, lead, price, tenant_name, address=None):
    first = (lead.get("first") or "there").strip() or "there"
    subj = f"Still looking at the {row['model']}?"
    body = (f"Hi {first},\n\nYou asked us about a {row['model']} earlier. We have a {_unit_label(row)} (stock {row.get('stock') or 'n/a'}) "
            f"advertised at {money(price)} at {tenant_name}. If it's still on your list, I'm happy to set up a quick look or a test drive.\n\n{signature(tenant_name, address)}")
    return subj, body

def evidence_of(row):
    dec = next((c for c in row["comps"] if c.get("state") == "compared" and row["cheapest"] and c["cid"] == row["cheapest"]["cid"]), None)
    if not dec:
        return None
    ref = dec["ref"]
    return {"competitor": dec["name"], "competitor_price": ref["price"], "competitor_unit": ref["name"], "competitor_vin": ref["vin"], "competitor_stock": ref.get("stock"), "competitor_url": ref["url"],
            "captured_at": dec["captured_at"], "gap": row["gap"], "confidence": dec["confidence"], "match_type": dec["match_type"],
            "flags": [f["text"] for f in dec["flags"]], "basis": ref["basis"]}

def create_for_unit(scope, actor, row, tenant_name, tenant_id, leads=None, address=None, kinds=None, sim_leads=None):
    """Create the action set for one unit row (from analysis). Returns the created actions. Everything is 'pending'."""
    rec = row["rec"]
    if rec["action"] in ("none", "hold") or not rec.get("target"):
        raise ValueError("No repricing suggestion for this unit (" + rec["action"] + "). Nothing to draft.")
    new_price = rec["target"]
    kinds = kinds or ["reprice", "lead_match", "lead_followup"]
    created, existing = [], _load(scope)
    with lock():
        # supersede older pending actions for the same unit
        for a in existing.values():
            if a.get("vin") == row["vin"] and a["status"] == "pending" and a["kind"] in kinds:
                a["status"] = "superseded"; a["superseded_at"] = now_iso()
        ev = evidence_of(row)
        snap = {"name": row["name"], "vin": row["vin"], "stock": row["stock"], "price": row["price"], "msrp": row["msrp"], "cond": row["cond"], "miles": row["miles"], "photo": row["photo"]}
        rid = next((a["id"] for a in existing.values() if a.get("vin") == row["vin"] and a["kind"] == "reprice" and a["status"] in ("pending", "approved")), None)
        if "reprice" in kinds:
            reasoning = list(rec["reasoning"]) + [("Guardrail: " + g) for g in rec["guardrails"]]
            a = {"id": _aid(), "tenant": tenant_id, "vin": row["vin"], "kind": "reprice", "status": "pending", "created_at": now_iso(), "created_by": actor,
                 "title": f"{'Raise' if rec['action'] == 'raise' else 'Lower'} {row['name']} to {money(new_price)}",
                 "subject": None, "body": f"Suggested new advertised price: {money(new_price)} (now {money(row['price'])}, change {money(new_price - row['price'])}).\n\n" + "\n".join("• " + r for r in reasoning),
                 "recommendation": {"action": rec["action"], "from": row["price"], "to": new_price, "change": new_price - row["price"], "margin": rec.get("margin")},
                 "unit": snap, "evidence": ev, "depends_on": None, "delivery": "none: internal decision, nothing is sent"}
            existing[a["id"]] = a; created.append(a); rid = a["id"]
        if rec["action"] != "raise":     # lead messages only make sense for price drops
            if "lead_match" in kinds or "lead_followup" in kinds:
                open_, past = leads_src.leads_on_unit(leads or [], row)
                if "lead_match" in kinds:
                    for l in open_[:25]:
                        subj, body = draft_lead_match(row, l, new_price, tenant_name, address)
                        a = {"id": _aid(), "tenant": tenant_id, "vin": row["vin"], "kind": "lead_match", "status": "pending", "created_at": now_iso(), "created_by": actor,
                             "title": f"Price update to {l.get('first','')} {l.get('last','')}".strip() + f" · {row['name']}", "subject": subj, "body": body,
                             "to": {"lead_id": l["id"], "name": f"{l.get('first','')} {l.get('last','')}".strip(), "email": l.get("email"), "origin": l.get("origin", "platform")},
                             "unit": snap, "evidence": None, "depends_on": rid, "hold_until_repriced": True,
                             "delivery": "none: approved drafts are not sent by this module"}
                        existing[a["id"]] = a; created.append(a)
                if "lead_followup" in kinds:
                    for l in past[:25]:
                        subj, body = draft_followup(row, l, new_price, tenant_name, address)
                        a = {"id": _aid(), "tenant": tenant_id, "vin": row["vin"], "kind": "lead_followup", "status": "pending", "created_at": now_iso(), "created_by": actor,
                             "title": f"Follow-up to {l.get('first','')} {l.get('last','')}".strip() + f" · {row['model']}", "subject": subj, "body": body,
                             "to": {"lead_id": l["id"], "name": f"{l.get('first','')} {l.get('last','')}".strip(), "email": l.get("email"), "origin": l.get("origin", "platform")},
                             "unit": snap, "evidence": None, "depends_on": rid, "hold_until_repriced": True,
                             "delivery": "none: approved drafts are not sent by this module"}
                        existing[a["id"]] = a; created.append(a)
        _save(scope, existing)
        for a in created:
            audit(scope, actor, "action.created", "action", a["id"], {"kind": a["kind"], "vin": a["vin"], "title": a["title"]})
    return created

def _get(scope, aid):
    d = _load(scope)
    a = d.get(aid)
    if not a:
        raise KeyError("action not found")
    return d, a

def edit(scope, actor, aid, subject=None, body=None):
    with lock():
        d, a = _get(scope, aid)
        if a["status"] != "pending":
            raise ValueError(f"action is {a['status']}; only pending actions can be edited")
        if body is not None:
            if not isinstance(body, str) or not body.strip() or len(body) > MAX_BODY:
                raise ValueError("body must be 1-4000 characters")
            a["body"] = body
        if subject is not None and a.get("subject") is not None:
            if not isinstance(subject, str) or len(subject) > 200:
                raise ValueError("subject too long")
            a["subject"] = subject
        a["edited"] = True
        _save(scope, d)
        audit(scope, actor, "action.edited", "action", aid, {})
    return a

def reject(scope, actor, aid, reason=None):
    with lock():
        d, a = _get(scope, aid)
        if a["status"] != "pending":
            raise ValueError(f"action is {a['status']}, not pending")
        a["status"] = "rejected"; a["rejected_at"] = now_iso(); a["rejected_by"] = actor; a["reason"] = (reason or "")[:300]
        _save(scope, d)
        audit(scope, actor, "action.rejected", "action", aid, {"reason": a["reason"]})
    return a

def approve(scope, actor, aid, override_dependency=False):
    with lock():
        d, a = _get(scope, aid)
        if a["status"] != "pending":
            raise ValueError(f"action is {a['status']}, not pending")
        if a.get("depends_on") and not override_dependency:
            dep = d.get(a["depends_on"])
            if dep and dep["status"] != "approved":
                raise ValueError("Approve the repricing suggestion first (the price on your site must change before customers are told about it), or override.")
        a["status"] = "approved"; a["approved_at"] = now_iso(); a["approved_by"] = actor
        if a["kind"] == "reprice":
            v = {"id": "v_" + secrets.token_hex(6), "action_id": aid, "vin": a["vin"], "unit": a["unit"], "kind": a["recommendation"]["action"],
                 "from": a["recommendation"]["from"], "to": a["recommendation"]["to"], "accepted_at": a["approved_at"], "accepted_by": actor,
                 "evidence": a.get("evidence"), "margin": a["recommendation"].get("margin"), "outcomes": [], "note": "Dealer accepted this price change. Outcomes below are only real recorded events."}
            vals = read_json(scope.p("value.json"), []) or []
            vals.append(v)
            atomic_write(scope.p("value.json"), vals)
            audit(scope, actor, "value.logged", "value", v["id"], {"vin": a["vin"], "from": v["from"], "to": v["to"]})
        else:
            a["handoff"] = {"state": "not_sent", "note": "Approved and stored in Dealer Bot. This module never sends; delivery only happens through the platform's send pipeline after a provider is configured."}
        _save(scope, d)
        audit(scope, actor, "action.approved", "action", aid, {"kind": a["kind"], "override": bool(override_dependency)})
    return a

# ---------------------------------------------------------------------------------------------------- value tracking
def value_log(scope, tenant_id, current_rows=None, sold=None):
    """Accepted price changes + real recorded outcomes. Outcomes come only from: (1) the platform's recorded sold leads, (2) the dealer's own
    manual entries, (3) the listing disappearing from the dealer's public site (labeled as 'no longer listed', NOT as sold)."""
    vals = read_json(scope.p("value.json"), []) or []
    rows = {r["vin"]: r for r in (current_rows or [])}
    out = []
    for v in vals:
        v = dict(v)
        outs = list(v.get("outcomes") or [])
        r = rows.get(v["vin"])
        if current_rows is not None:
            if r is None:
                outs.append({"kind": "unlisted", "at": None, "source": "inventory sync", "text": "No longer on your public site in the latest read (could be sold, moved or removed; not confirmed as a sale)."})
            elif r["price"] is not None:
                v["current_price"] = r["price"]; v["current_captured_at"] = r["captured_at"]
                v["price_matches_accepted"] = abs(r["price"] - v["to"]) <= 1
                v["days_since"] = None
        for s in (sold or []):
            sv = s.get("vehicle") or {}
            if str(sv.get("vin") or "").lower() == v["vin"].lower() and (s.get("at") or 0):
                outs.append({"kind": "sold_lead", "at": s["at"], "source": "platform lead record", "text": "A lead on this unit was marked sold in Dealer Bot."})
        v["outcomes"] = outs
        out.append(v)
    out.sort(key=lambda v: v["accepted_at"], reverse=True)
    return out

def add_outcome(scope, actor, vid, kind, note=None):
    if kind not in ("sold", "lead", "appointment", "no_effect"):
        raise ValueError("kind must be sold, lead, appointment or no_effect")
    with lock():
        vals = read_json(scope.p("value.json"), []) or []
        v = next((x for x in vals if x["id"] == vid), None)
        if not v:
            raise KeyError("value entry not found")
        v["outcomes"].append({"kind": "manual_" + kind, "at": now_iso(), "source": f"entered by {actor}", "text": (note or "")[:300]})
        atomic_write(scope.p("value.json"), vals)
        audit(scope, actor, "value.outcome", "value", vid, {"kind": kind})
    return v
