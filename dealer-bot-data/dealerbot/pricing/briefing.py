"""Daily briefing + follow-up triggers built from analysis rows and observed change events. Real numbers only."""
import datetime
from .analysis import money, short_ct
from .store import read_json, atomic_write, now_iso

def _tol(p, st):
    return max(st["tolerance_abs"], p * st["tolerance_pct"] / 100)

def triggers(analysis, events, scope_done, st, hours=72):
    """Follow-up triggers from real change events.
       competitor_drop: a competitor's price fell (above the noise threshold) on a model/trim we stock and we are now higher.
       own_change:      our own advertised price changed (above threshold): leads on that unit can be told."""
    since = (datetime.datetime.now().astimezone() - datetime.timedelta(hours=hours)).isoformat()
    rows_by_vin = {r["vin"]: r for r in analysis["rows"]}
    rows_by_key = {}
    for r in analysis["rows"]:
        if r["key"]:
            rows_by_key.setdefault((r["cond"], r["key"]), []).append(r)
    out, seen = [], set()
    for e in events:
        if not e.get("threshold_pass") or (e.get("at") or "") < since:
            continue
        if e["kind"] == "price_drop" and e["store_id"] != "own" and e.get("key"):
            for r in rows_by_key.get((e["cond"], e["key"]), []):
                if r["position"] != "higher" or not r["price"]:
                    continue
                tid = f"cd:{e['id']}:{r['vin']}"
                if tid in seen: continue
                seen.add(tid)
                out.append({"id": tid, "kind": "competitor_drop", "at": e["at"], "vin": r["vin"], "name": r["name"], "store": e["store"],
                            "text": f"{e['store']} dropped a {e['name']} from {money(e['from'])} to {money(e['to'])} ({money(e['delta'])}). You are now {money(abs(r['gap']))} higher on {r['name']} (stock {r['stock']}).",
                            "dollars": abs(r["gap"]), "done": tid in scope_done, "source": f"{e['store']} public site, read {short_ct(e['at'])}"})
        elif e["kind"] in ("price_drop", "price_rise") and e["store_id"] == "own":
            r = rows_by_vin.get(e["vin"])
            if not r: continue
            tid = f"oc:{e['id']}"
            if tid in seen: continue
            seen.add(tid)
            verb = "dropped" if e["kind"] == "price_drop" else "rose"
            out.append({"id": tid, "kind": "own_change", "at": e["at"], "vin": r["vin"], "name": r["name"], "store": e["store"],
                        "text": f"Your advertised price on {r['name']} (stock {r['stock']}) {verb} from {money(e['from'])} to {money(e['to'])} ({money(e['delta'])})." + (" Leads on this unit can be told about the drop." if e["kind"] == "price_drop" else ""),
                        "dollars": abs(e["delta"]), "done": tid in scope_done, "source": f"{e['store']} public site, read {short_ct(e['at'])}", "can_draft": e["kind"] == "price_drop"})
    out.sort(key=lambda t: (t["done"], -t["dollars"]))
    return out

def build(analysis, events, scope_done, n=8):
    st = analysis["settings"]
    rows = analysis["rows"]
    fresh = analysis["summary"]["freshness"]
    items = []
    def item(kind, r, title, detail, dollars, cta):
        items.append({"kind": kind, "vin": r["vin"], "name": r["name"], "stock": r["stock"], "title": title, "detail": detail, "dollars": dollars, "cta": cta,
                      "confidence": r.get("confidence"), "cond": r["cond"]})
    risk = [r for r in rows if r["opp"] and r["opp"]["kind"] == "at_risk" and r["rec"]["action"] in ("match", "split") and r["confidence"] in ("high", "medium")]
    risk.sort(key=lambda r: (-r["opp"]["dollars"] if r["confidence"] == "high" else 1e9 - r["opp"]["dollars"]))
    for r in risk[:n]:
        c = r["cheapest"]
        margin = r["rec"].get("margin")
        det = f"{c['name']} {money(c['price'])} vs you {money(r['price'])}. Suggested: {r['rec']['action'].replace('split', 'split the difference')} → {money(r['rec']['target'])}."
        if margin and margin.get("gross_after") is not None:
            det += f" Gross after ({margin['basis']}): {money(margin['gross_after'])}."
        item("reprice", r, f"{money(r['opp']['dollars'])} higher: {r['name']}", det, r["opp"]["dollars"], "draft")
    room = [r for r in rows if r["rec"]["action"] == "raise" and r["confidence"] in ("high", "medium")]
    room.sort(key=lambda r: -r["opp"]["dollars"])
    for r in room[:max(2, n // 2)]:
        c = r["cheapest"]
        item("raise", r, f"Room to raise {money(r['rec']['change'])}: {r['name']}", f"{c['name']} is {money(r['opp']['dollars'])} higher ({money(c['price'])} vs your {money(r['price'])}). Suggested {money(r['rec']['target'])}.", r["rec"]["change"], "draft")
    trig = triggers(analysis, events, scope_done, st)
    problems = list(fresh["problems"])
    if fresh["state"] in ("stale", "very_stale", "never"):
        problems.append(f"Data freshness: {fresh['state'].replace('_', ' ')}; oldest capture {short_ct(fresh['oldest_capture'])}.")
    m = analysis["summary"]["margin"]
    return {"generated_at": now_iso(), "as_of": fresh["oldest_capture"], "source_note": "Advertised prices read from each dealer's public website at the capture times shown; not a valuation and not the competitor's deal or out-the-door price.",
            "top_actions": items[:n + max(2, n // 2)], "triggers": trig[:20], "trigger_count_open": sum(1 for t in trig if not t["done"]),
            "problems": problems, "needs_input": ([] if m["units_with_cost"] else ["Enter unit costs (or set an explicit assumption in Settings) to see margin at stake; until then only price gaps are shown."]),
            "totals": {"at_risk_units": sum(1 for r in rows if r["position"] == "higher"), "room_units": sum(1 for r in rows if r["position"] == "lower"),
                       "at_risk_dollars": analysis["summary"]["at_risk_dollars_total"], "room_dollars": analysis["summary"]["room_dollars_total"]}}
