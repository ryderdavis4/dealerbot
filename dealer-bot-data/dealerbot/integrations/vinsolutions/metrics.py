"""Manager 'money' metrics. Every number is computed from (a) leads that arrived through the inbound channel, (b) activities
Dealer Bot logged, or (c) outcome rows the dealer imported. If a source is empty the metric is None / an empty list and the
UI shows an empty state. Nothing is estimated."""
import datetime, statistics, os, json
from . import store, outcomes
from .outcomes import parse_dt

RESPONSE_DELIVERY = ("sent", "imported")


def _pct(vals, p):
    if not vals:
        return None
    s = sorted(vals); return s[min(len(s) - 1, max(0, int(-(-p * len(s) // 1)) - 1))]


def _vehicle_name(l):
    v = l.get("vehicle") or {}
    return " ".join(x for x in [v.get("year"), v.get("make"), v.get("model"), v.get("trim")] if x) or "Vehicle not specified"


def _tenant_market(tid):
    """Read-only look at the engine's public price data for this tenant (real public prices, with capture time)."""
    for base in (store.data_root(), os.path.join(store.ROOT, "tenants")):     # engine-owned public price data (read-only here)
        d = os.path.join(base, tid)
        try:
            return json.load(open(os.path.join(d, "matches.json"))), json.load(open(os.path.join(d, "inventory.json")))
        except (OSError, ValueError):
            continue
    return None, None


def compute(tid, days=30, now=None, market=None, simulated=False, data=None):
    """data (optional) = dict(leads, activity, outcomes, cfg) for the simulated example; otherwise loaded from the store."""
    now = now or datetime.datetime.now().astimezone()
    cfg = data["cfg"] if data else store.load_cfg(tid)
    all_leads = data["leads"] if data else store.leads(tid)
    acts = data["activity"] if data else store.activity(tid)
    oc = data["outcomes"] if data else store.outcomes(tid)
    start = now - datetime.timedelta(days=days)
    miss_min = cfg.get("missed_after_minutes", 30); infl_days = cfg.get("influence_days", 14)
    real = [l for l in all_leads if not l.get("test")]
    test_n = len(all_leads) - len(real)
    lead_in = [l for l in real if (parse_dt(l["received_at"]) or now) >= start]

    by_lead = {}
    for a in acts:
        by_lead.setdefault(a.get("lead_id"), []).append(a)

    answered, missed, waiting, rts = [], [], [], []
    approved_only = 0
    for l in lead_in:
        recv = parse_dt(l["received_at"])
        ev = [a for a in by_lead.get(l["id"], []) if a["kind"] in ("reply_sent", "first_response_import") and a.get("delivery") in RESPONSE_DELIVERY]
        ev_t = sorted(parse_dt(a["at"]) for a in ev if parse_dt(a["at"]))
        if ev_t:
            answered.append(l)
            sec = (ev_t[0] - recv).total_seconds()
            if sec >= 0:
                rts.append(sec)
            continue
        if any(a["kind"] == "reply_sent" and a.get("delivery") == "approved" for a in by_lead.get(l["id"], [])):
            approved_only += 1
        age_min = (now - recv).total_seconds() / 60
        (missed if age_min > miss_min else waiting).append((l, age_min))

    def appt_evt(kind, delivery=None):
        return [a for a in acts if a["kind"] == kind and (parse_dt(a["at"]) or now) >= start and (delivery is None or a.get("delivery") in delivery)]
    appts_bot = appt_evt("appointment_set")
    rows = oc["rows"]
    in_period = lambda r: (parse_dt(r.get("date")) or now) >= start
    sold_rows = [r for r in rows if r["status"] == "sold" and in_period(r)]
    lost_rows = [r for r in rows if r["status"] == "lost" and in_period(r)]
    appt_crm = [r for r in rows if r["status"] in ("appointment_set", "appointment_showed") and in_period(r)]
    showed_crm = [r for r in rows if r["status"] == "appointment_showed" and in_period(r)]

    # attribution over ALL real leads (a sale in the period may come from an older lead)
    attr = {"influenced_price_match": 0, "influenced_response": 0, "not_attributed": 0, "unmatched": 0}
    sold_detail = []
    for r in sold_rows:
        lead, how = outcomes.match_lead(r, real)
        label, why = outcomes.attribute(r, lead, acts, infl_days)
        attr[label] += 1
        sold_detail.append({"name": f"{r.get('first', '')} {r.get('last', '')}".strip() or "(no name)", "date": r["date"], "gross": r["gross"], "stock": r.get("stock"), "label": label,
                            "reason": why, "match": how, "lead_id": lead["id"] if lead else None})
    gross_rows = [r["gross"] for r in sold_rows if r["gross"] is not None]

    # outcome lookup per lead (for price-match table)
    outcome_of = {}
    for r in rows:
        if r["status"] in ("sold", "lost"):
            lead, _ = outcomes.match_lead(r, real)
            if lead:
                prev = outcome_of.get(lead["id"])
                if not prev or (r.get("date") or "") >= (prev.get("date") or ""):
                    outcome_of[lead["id"]] = r

    # price-match actions
    pm_actions = []
    for a in sorted([a for a in acts if a["kind"] == "price_match_approved" and (parse_dt(a["at"]) or now) >= start], key=lambda a: a["at"], reverse=True):
        alerts = [x for x in acts if x["kind"] == "price_match_alert_sent" and x.get("action_id") == a.get("action_id") and x.get("delivery") in RESPONSE_DELIVERY]
        res = {"sold": 0, "lost": 0, "open": 0}
        infl = 0
        for x in alerts:
            r = outcome_of.get(x["lead_id"])
            res["sold" if r and r["status"] == "sold" else "lost" if r and r["status"] == "lost" else "open"] += 1
            if r and r["status"] == "sold":
                lead = next((l for l in real if l["id"] == x["lead_id"]), None)
                lab, _ = outcomes.attribute(r, lead, acts, infl_days)
                infl += lab == "influenced_price_match"
        approved_n = len([x for x in acts if x["kind"] == "price_match_alert_sent" and x.get("action_id") == a.get("action_id") and x.get("delivery") == "approved"])
        pm_actions.append({"at": a["at"], "unit": a.get("unit"), "from": a.get("from_price"), "to": a.get("to_price"), "competitor": a.get("competitor"),
                           "delivery": a.get("delivery"), "alerts_sent": len(alerts), "alerts_approved_not_sent": approved_n, "outcomes": res, "influenced_sold": infl,
                           "basis": a.get("basis") or ""})

    # missed opportunities
    unanswered = [{"lead_id": l["id"], "name": f"{l.get('first', '')} {l.get('last', '')}".strip(), "source": l.get("source"), "vehicle": _vehicle_name(l), "received_at": l["received_at"],
                   "age_min": round(age)} for l, age in sorted(missed, key=lambda x: -x[1])]
    gaps, waiting_shoppers = [], []
    mk = market if market is not None else _tenant_market(tid)
    m, inv = mk if isinstance(mk, tuple) else (mk, None)
    if m and inv and not simulated:
        units = {u.get("vin"): u for u in inv.get("units", [])}
        pairs = [p for c in m.get("competitors", []) for p in c.get("pairs", []) if p.get("gap") is not None and p["gap"] < 0]
        alerted = {x["lead_id"] for x in acts if x["kind"] == "price_match_alert_sent"}
        open_leads = [l for l in real if l["id"] not in outcome_of and l["id"] not in alerted]
        for p in sorted(pairs, key=lambda p: p["gap"])[:60]:
            own = p.get("own") or {}; u = units.get(own.get("vin")) or {}
            first = parse_dt(u.get("first_seen_at") or ""); tracked = (now - first).days if first else None
            changes = len(u.get("price_history") or [])
            models = f"{p['year']} {p['model']} {p['trim']}".strip()
            shoppers = [l for l in open_leads if (l.get("vehicle") or {}).get("model", "").lower() == p["model"].lower() and str((l.get("vehicle") or {}).get("year") or p["year"]) == str(p["year"])]
            gaps.append({"unit": models, "stock": own.get("stock_number"), "your_price": own.get("advertised_price_with_fees"), "rival_price": (p.get("competitor") or {}).get("advertised_price_with_fees"),
                         "gap": p["gap"], "like_for_like": p.get("like_for_like"), "days_tracked": tracked, "price_changes_seen": changes,
                         "unchanged_days": tracked if (changes == 0 and tracked is not None) else None, "basis": p.get("price_basis"), "captured_at": own.get("captured_at") or inv.get("captured_at"), "open_shoppers": len(shoppers)})
            for l in shoppers:
                waiting_shoppers.append({"lead_id": l["id"], "name": f"{l.get('first', '')} {l.get('last', '')}".strip(), "vehicle": models, "gap": p["gap"]})
    gaps.sort(key=lambda g: (-g["open_shoppers"], g["gap"]))
    stale = gaps[:12]

    imports = [{k: i[k] for k in ("id", "filename", "at", "source", "rows_accepted", "rows_new", "rows_rejected")} for i in oc.get("imports", [])][-5:]
    n_answered, n_missed = len(answered), len(missed)
    out = {
        "tenant": tid, "generated_at": now.replace(microsecond=0).isoformat(), "simulated": simulated,
        "period": {"days": days, "start": start.replace(microsecond=0).isoformat(), "end": now.replace(microsecond=0).isoformat()},
        "config": {"missed_after_minutes": miss_min, "influence_days": infl_days},
        "leads": {"received": len(lead_in), "answered": n_answered, "missed": n_missed, "waiting": len(waiting), "test_excluded": test_n, "approved_not_sent": approved_only,
                  "answered_rate": (round(100 * n_answered / (n_answered + n_missed)) if (n_answered + n_missed) else None)},
        "response": {"n": len(rts), "median_sec": (statistics.median(rts) if rts else None), "p90_sec": _pct(rts, .9),
                     "basis": "Lead arrival to first SENT reply (Dealer Bot log or CRM import). Approved-but-unsent replies and CRM auto-responses are not counted."},
        "appointments": {"dealerbot_logged": len(appts_bot), "crm_confirmed": len(appt_crm), "crm_showed": len(showed_crm)},
        "deals": {"sold": len(sold_rows), "lost": len(lost_rows), "gross_total": (sum(gross_rows) if gross_rows else None), "rows_with_gross": len(gross_rows),
                  "rows_without_gross": len(sold_rows) - len(gross_rows), "attribution": attr, "detail": sold_detail[:25]},
        "price_match": {"actions": pm_actions[:20], "alerts_sent": sum(a["alerts_sent"] for a in pm_actions)},
        "missed": {"unanswered": unanswered[:25], "stale_prices": stale, "price_basis_note": "Units where a rival's public advertised price (incl. fees, as read from their site) is below yours. 'Unchanged' only counts days since Dealer Bot first saw the unit; older history is unknown.", "waiting_shoppers": waiting_shoppers[:25]},
        "imports": imports,
        "rules": [r.format(days=infl_days) for r in outcomes.RULES],
        "empty": {"leads": not real, "outcomes": not rows, "price_match": not pm_actions, "market": not (m and inv) or simulated},
    }
    return out
