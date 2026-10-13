"""Matching, opportunity ranking and recommendations. Pure functions over the synced public inventory
files plus dealer-entered rules/costs. No network, no sends. Nothing is invented:

  * prices/MSRPs/photos/dates are exactly what the dealer sites published (and the capture time of each is carried along)
  * margin is computed ONLY from a cost the dealer entered (or an assumption the dealer explicitly set, labeled 'assumed')
  * recommendations are rule outputs from the dealer's own settings, with the numbers shown
"""
import os, re, json, datetime, hashlib
from .store import read_json, now_iso, DATA_ROOT
from . import settings as S, stickers as STK

TENANTS_DIR = os.environ.get("DEALERBOT_TENANTS_DIR") or os.path.join(DATA_ROOT, "tenants")
MILEAGE_BANDS = [(0, 5000), (5000, 15000), (15000, 30000), (30000, 50000), (50000, 75000), (75000, 100000), (100000, 10**9)]
CONF_ORDER = {"high": 0, "medium": 1, "low": 2}

def money(n):
    if n is None:
        return "–"
    return ("-" if n < 0 else "") + "${:,.0f}".format(abs(n))

def band_of(m):
    if m is None:
        return None
    for i, (lo, hi) in enumerate(MILEAGE_BANDS):
        if lo <= m < hi:
            return i
    return None

def band_label(i):
    if i is None:
        return None
    lo, hi = MILEAGE_BANDS[i]
    return f"{lo:,}+ mi" if hi >= 10**9 else f"{lo:,}–{hi:,} mi"

def parse_iso(s):
    try:
        return datetime.datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None

def parse_invdate(s):
    try:
        return datetime.datetime.strptime(str(s), "%Y/%m/%d").date()
    except (TypeError, ValueError):
        return None

def eff_price(u):
    if u.get("call_for_price"):
        return None, None
    for f, b in (("advertised_price_with_fees", "with_fees"), ("advertised_headline_price", "headline")):
        p = u.get(f)
        if isinstance(p, (int, float)) and 500 <= p <= 2_000_000:
            return float(p), b
    return None, None

def cond_class(u):
    return "new" if (u.get("condition") or "").lower() == "new" else "used"

def norm_txt(s):
    return re.sub(r"\s+", " ", (s or "").strip().lower())

def unit_key(u):
    try:
        y = int(u.get("year"))
    except (TypeError, ValueError):
        return None
    mk, md, tr = norm_txt(u.get("make")), norm_txt(u.get("model")), norm_txt(u.get("trim"))
    if not (mk and md and tr):
        return None
    return (y, mk, md, tr)

def loose_key(u):
    k = unit_key(u)
    if not k:
        return None
    t = re.sub(r"\s*\([^)]*\)", "", k[3]).strip()
    return (k[0], k[1], k[2], t) if t else None

_ENG_TOK = re.compile(r"(\d\.\d)\s*l|\b(turbo|diesel|duramax|hybrid|electric|v6|v8|i4|v-6|v-8)\b", re.I)
def engine_sig(e):
    toks = set()
    for m in _ENG_TOK.finditer(e or ""):
        toks.add((m.group(1) or m.group(2)).lower().replace("-", ""))
    return toks

def rebates_total(u):
    return round(sum(-(r.get("amount") or 0) for r in (u.get("rebates_included") or []) if (r.get("amount") or 0) < 0), 2)

def compact(u, store_id, store_name, captured_at):
    p, basis = eff_price(u)
    cc = cond_class(u)
    msrp = u.get("msrp") if cc == "new" and isinstance(u.get("msrp"), (int, float)) and u.get("msrp") > 0 else None
    inv = parse_invdate(u.get("inventory_date"))
    return {
        "vin": u.get("vin"), "stock": u.get("stock_number"), "store_id": store_id, "store": store_name,
        "cond": cc, "certified": bool(u.get("certified")) or (u.get("condition") or "").lower().startswith("certified"),
        "year": u.get("year"), "make": u.get("make"), "model": u.get("model"), "trim": u.get("trim"),
        "name": u.get("name") or f"{u.get('year')} {u.get('make')} {u.get('model')} {u.get('trim') or ''}".strip(),
        "color": u.get("exterior_color"), "miles": u.get("mileage"), "body": u.get("body"), "engine": u.get("engine"),
        "msrp": msrp, "price": p, "basis": basis, "dealer_price": u.get("dealer_price"),
        "headline_label": u.get("advertised_headline_label"),
        "rebates": rebates_total(u), "rebate_names": [r.get("name") for r in (u.get("rebates_included") or [])],
        "conditional": u.get("conditional_total") or 0, "conditional_names": [r.get("name") for r in (u.get("conditional_offers") or [])],
        "call_for_price": bool(u.get("call_for_price")) or (p is None and not u.get("advertised_headline_price") and not u.get("advertised_price_with_fees")),
        "above_msrp": bool(msrp and p and p > msrp + 0.5),
        "status": u.get("status"), "in_transit": bool(u.get("in_transit")),
        "inv_date": inv.isoformat() if inv else None,
        "photo": u.get("photo_url"), "url": u.get("detail_url"),
        "captured_at": u.get("captured_at") or captured_at, "first_seen": u.get("first_seen_at"), "last_changed": u.get("last_changed_at"),
        "history": u.get("price_history") or [], "key": unit_key(u), "lkey": loose_key(u),
        "stk": None, "stk_src": None, "stk_url": u.get("window_sticker_url"),
    }

def _sticker_raw(u, demo):
    """The unit's window sticker: DEMO stores carry simulated sticker lines (marked DEMO); real stores use ONLY the cached label
    fetched from the listing's own window-sticker link (pricing.stickers). Nothing else counts."""
    s = u.get("sticker")
    if isinstance(s, dict) and s.get("ok"):
        if demo and not s.get("demo"): return None, None
        return s, ("DEMO sticker (simulated)" if s.get("demo") else "inventory feed")
    if demo or not u.get("vin"): return None, None
    rec = STK.cached(u["vin"])
    return (rec["parsed"], "window sticker linked from the listing") if STK.usable(rec) else (None, None)

def attach_stickers(units_by_doc, demo):
    parsed = []
    for u, c in units_by_doc:
        st, src = _sticker_raw(u, demo)
        c["stk"], c["stk_src"] = st, src
        if st: parsed.append(st)
    joins = STK.learn_joins(parsed)
    for _, c in units_by_doc:
        if c["stk"]: c["stk"] = STK.apply_joins(c["stk"], joins)

# ------------------------------------------------------------------------------------------------ loading
def load_tenant(tid):
    d = os.path.join(TENANTS_DIR, tid)
    cfg = read_json(os.path.join(d, "config.json"))
    if not cfg:
        return None
    own = read_json(os.path.join(d, "inventory.json"), {}) or {}
    comps = {}
    for c in cfg.get("competitors", []):
        comps[c["id"]] = {"cfg": c, "doc": read_json(os.path.join(d, "competitors", c["id"] + ".json"), {}) or {}}
    return {"cfg": cfg, "own": own, "comps": comps}

def store_meta(sid, name, doc, st):
    cap = parse_iso(doc.get("captured_at"))
    now = datetime.datetime.now().astimezone()
    age_h = round((now - cap).total_seconds() / 3600, 2) if cap else None
    if age_h is None:
        state = "never"
    elif age_h > st["very_stale_hours"]:
        state = "very_stale"
    elif age_h > st["fresh_hours"]:
        state = "stale"
    else:
        state = "fresh"
    counts = doc.get("counts") or {}
    return {"id": sid, "name": name, "captured_at": doc.get("captured_at"), "age_hours": age_h, "state": state,
            "status": doc.get("status"), "stale_flag": bool(doc.get("stale")), "errors": (doc.get("errors") or [])[:5],
            "last_attempt": doc.get("last_attempt"), "counts": counts, "changes": doc.get("changes"),
            "platform": (doc.get("store") or {}).get("platform"), "site": (doc.get("store") or {}).get("website_url"),
            "units_with_price": sum(1 for u in doc.get("units", []) if eff_price(u)[0])}

# ------------------------------------------------------------------------------------------------ matching
def _ref_new(own, cands):
    """Reference competitor unit for a new-vehicle comparison: same MSRP first, else closest MSRP; lowest price breaks ties."""
    def k(c):
        if own["msrp"] and c["msrp"]:
            return (abs(c["msrp"] - own["msrp"]), c["price"])
        return (10**9, c["price"])
    return min(cands, key=k)

def _ref_used(own, cands):
    def k(c):
        return (abs((c["miles"] or 0) - (own["miles"] or 0)), c["price"])
    return min(cands, key=k)

def compare_pair(own, comp_idx, comp_info, st):
    """Compare one own unit with one competitor's units. Returns a dict (always) describing the comparison state."""
    cc = own["cond"]
    key = own["key"]
    out = {"cid": comp_info["id"], "name": comp_info["name"], "captured_at": comp_info.get("captured_at"), "state": None, "flags": []}
    if not key:
        out["state"] = "no_key"; return out
    group = comp_idx.get((cc, key), [])
    trim_note = None
    if not group and own.get("lkey"):
        group = comp_idx.get(("L", cc, own["lkey"]), [])
        if group:
            trim_note = {"code": "trim_label", "text": f"Trim labels differ only by a package code in parentheses (yours '{own['trim']}' vs '{group[0]['trim']}'); treated as the same trim. Verify before acting."}
    if cc == "used":
        ob = band_of(own["miles"])
        if ob is None:
            out["state"] = "no_miles"; return out
        group = [c for c in group if band_of(c["miles"]) == ob]
        out["band"] = band_label(ob)
    out["n_same"] = len(group)
    if not group:
        out["state"] = "no_match"; return out
    priced = [c for c in group if c["price"]]
    out["n_priced"] = len(priced)
    if not priced:
        out["state"] = "comp_no_price"; out["flags"].append({"code": "comp_call_for_price", "text": "Competitor lists a matching unit with no published price (\"Call for price\"); excluded from gaps."})
        return out
    if not own["price"]:
        out["state"] = "own_no_price"; return out
    # STRICT window-sticker rule: only a rival car whose label has exactly the same trim, powertrain and option lines
    # gets a TRUE gap. Everything else is shown with its line-by-line difference and no gap number.
    sc = []
    for c in priced:
        if own["stk"] and c["stk"]:
            cm = STK.compare(own["stk"], c["stk"]); sc.append((c, cm))
        else:
            sc.append((c, None))
    exact = [c for c, cm in sc if cm and cm["status"] == "exact"]
    if not exact:
        with_cmp = [(c, cm) for c, cm in sc if cm]
        if own["stk"] and with_cmp:
            c, cm = min(with_cmp, key=lambda t: (t[1]["differing_lines"] + (50 if t[1]["status"] != "differ" else 0), abs(t[0]["price"] - own["price"])))
            out.update(state="not_comparable", closest=ref_view(c) | {"sticker_src": c["stk_src"]}, raw_gap=round(c["price"] - own["price"], 2),
                       sticker=_stk_out(cm, own, c), n_no_sticker=sum(1 for _, x in sc if not x), label=cm["label"])
        else:
            c = min(priced, key=lambda c: abs(c["price"] - own["price"]))
            out.update(state="no_sticker", closest=ref_view(c), raw_gap=round(c["price"] - own["price"], 2), label="No sticker — can't verify",
                       missing=["yours"] if not own["stk"] else ["rival"])
        out["flags"].append({"code": "sticker_rule", "text": "No true gap: Dealer Bot only computes a gap against a rival car whose window sticker matches yours option for option."})
        return out
    priced = exact
    ref = min(exact, key=lambda c: c["price"])
    low = ref
    out["sticker"] = _stk_out(next(cm for c, cm in sc if c is ref), own, ref)
    out["n_exact"] = len(exact); out["n_candidates"] = len(sc)
    flags = out["flags"]
    if trim_note:
        flags.append(trim_note)
    gap = round(ref["price"] - own["price"], 2)
    lfl = False
    gap_adj = gap
    adj_note = None
    conf = "high"
    lfl = True
    flags.append({"code": "sticker_exact", "text": f"Exact window-sticker match: same trim, powertrain and every option line ({out['sticker']['src_yours']} / {out['sticker']['src_rival']}). True gap = rival price − your price."})
    if cc == "new":
        es_o, es_c = engine_sig(own["engine"]), engine_sig(ref["engine"])
        if es_o and es_c and es_o != es_c:
            flags.append({"code": "engine_diff", "text": f"Engine differs ({own['engine']} vs {ref['engine']})."}); conf = max(conf, "medium", key=CONF_ORDER.get)
        if own["body"] and ref["body"] and norm_txt(own["body"]) != norm_txt(ref["body"]):
            flags.append({"code": "body_diff", "text": f"Body style differs ({own['body']} vs {ref['body']})."}); conf = max(conf, "medium", key=CONF_ORDER.get)
        if ref["above_msrp"]:
            flags.append({"code": "comp_above_msrp", "text": f"Competitor advertises {money(ref['price'] - ref['msrp'])} above its MSRP (market adjustment likely)."})
        if own["above_msrp"]:
            flags.append({"code": "own_above_msrp", "text": f"Your advertised price is {money(own['price'] - own['msrp'])} above MSRP."})
        if ref["in_transit"]:
            flags.append({"code": "comp_in_transit", "text": "Competitor unit is listed as in transit (not yet on their lot)."})
    else:
        flags.append({"code": "used_looser", "text": f"Used: same window sticker and mileage band ({out.get('band')}). Condition and history can still differ."})
        dm = abs((ref["miles"] or 0) - (own["miles"] or 0))
        conf = "medium"
        if dm > 5000:
            conf = "low"; flags.append({"code": "miles_far", "text": f"Mileage differs by {dm:,} mi."})
        if own["certified"] != ref["certified"]:
            conf = "low"; flags.append({"code": "cpo_mismatch", "text": "One unit is Certified Pre-Owned and the other is not."})
        if ref["status"] and "courtesy" in ref["status"].lower():
            flags.append({"code": "courtesy", "text": "Competitor unit is a courtesy/loaner vehicle."})
    if trim_note:
        conf = max(conf, "medium", key=CONF_ORDER.get)
    if own["headline_label"] and ref["headline_label"] and own["basis"] == "headline" and ref["basis"] == "headline" and norm_txt(own["headline_label"]) != norm_txt(ref["headline_label"]):
        flags.append({"code": "label_differs", "text": f"Headline price labels differ ('{own['headline_label']}' vs '{ref['headline_label']}'); what each includes is not published in detail."})
    if own["basis"] != ref["basis"]:
        flags.append({"code": "basis_mismatch", "text": "Price basis differs (one side is the with-fees price, the other the headline price)."})
        conf = max(conf, "medium", key=CONF_ORDER.get)
    if own["rebates"] != ref["rebates"]:
        flags.append({"code": "rebates_differ", "text": f"Advertised prices include non-conditional rebates of {money(own['rebates'])} (you) vs {money(ref['rebates'])} (competitor). Conditional offers (military, first responder…) are excluded on both sides."})
    if abs((own["conditional"] or 0) - (ref["conditional"] or 0)) >= 500:
        flags.append({"code": "conditional_differs", "text": f"Conditional offers (military, first responder, etc.; not in either advertised price) total {money(own['conditional'])} at your store vs {money(ref['conditional'])} at the competitor, so a shopper's real price may differ from the advertised gap."})
    disc_o = (own["msrp"] - own["price"]) if own["msrp"] else None
    disc_c = (ref["msrp"] - ref["price"]) if ref["msrp"] else None
    out.update({
        "state": "compared", "ref": ref_view(ref), "lowest": ref_view(low) if low is not ref else None,
        "gap": gap, "gap_adj": gap_adj, "gap_used": gap_adj, "adj_note": adj_note, "lfl": lfl,
        "gap_vs_lowest": round(low["price"] - own["price"], 2), "confidence": conf,
        "match_type": "exact_sticker" if cc == "new" else "looser",
        "msrp_gap": round(ref["msrp"] - own["msrp"], 2) if (own["msrp"] and ref["msrp"]) else None,
        "discount_own": disc_o, "discount_comp": disc_c,
    })
    return out

def _stk_out(cm, own, c):
    return {"status": cm["status"], "label": cm["label"], "differing_lines": cm["differing_lines"], "only_yours": cm["only_yours"], "only_rival": cm["only_rival"],
            "on_both": cm["on_both"], "same_line_price_differs": cm["same_line_price_differs"], "powertrain": cm.get("powertrain"),
            "only_yours_priced": cm["only_yours_priced"], "only_rival_priced": cm["only_rival_priced"],
            "rpo_only_yours": cm["rpo_only_yours"][:30], "rpo_only_rival": cm["rpo_only_rival"][:30],
            "title_yours": own["stk"].get("title"), "title_rival": c["stk"].get("title"), "base_yours": own["stk"].get("base_msrp"), "base_rival": c["stk"].get("base_msrp"),
            "src_yours": own["stk_src"], "src_rival": c["stk_src"], "url_yours": own.get("stk_url"), "url_rival": c.get("stk_url"),
            "demo": bool(own["stk"].get("demo") or c["stk"].get("demo"))}

def ref_view(c):
    return {k: c.get(k) for k in ("vin", "stock", "name", "price", "basis", "msrp", "miles", "certified", "color", "trim", "dealer_price", "rebates", "conditional",
                                   "in_transit", "status", "inv_date", "photo", "url", "captured_at", "headline_label", "above_msrp", "engine", "body")} | {"history": _hist(c)}

# ------------------------------------------------------------------------------------------------ costs / margin
def cost_view(own, cost_entry, st):
    """Never invents a cost. Returns None fields when unknown."""
    ce = cost_entry or {}
    cost = ce.get("cost"); floor = ce.get("floor"); hb = ce.get("holdback")
    src = None; assumed = []
    if cost is not None:
        src = "entered"
    elif st.get("default_cost_pct_of_msrp") and own["msrp"]:
        cost = round(own["msrp"] * st["default_cost_pct_of_msrp"] / 100, 2); src = "assumed"; assumed.append("cost")
    if cost is not None and hb is None and st.get("holdback_pct_of_msrp") and own["msrp"]:
        hb = round(own["msrp"] * st["holdback_pct_of_msrp"] / 100, 2); assumed.append("holdback")
    eff = None if cost is None else round(cost - (hb or 0), 2)
    gross = None if (eff is None or not own["price"]) else round(own["price"] - eff, 2)
    return {"cost": ce.get("cost"), "floor": floor, "holdback": ce.get("holdback"), "eff_cost": eff, "source": src, "assumed": assumed,
            "gross_now": gross, "note": ce.get("note")}

def floor_for(own, cv, st):
    fl = []
    if cv["floor"]:
        fl.append((cv["floor"], "your unit floor"))
    if st.get("floor_pct_of_msrp") and own["msrp"]:
        fl.append((round(own["msrp"] * st["floor_pct_of_msrp"] / 100), f"{st['floor_pct_of_msrp']:g}% of MSRP rule"))
    if st.get("min_gross") and cv["eff_cost"] is not None:
        fl.append((round(cv["eff_cost"] + st["min_gross"]), f"cost + {money(st['min_gross'])} minimum gross" + (" (assumed cost)" if cv["source"] == "assumed" else "")))
    if not fl:
        return None, None
    v, why = max(fl, key=lambda x: x[0])
    return v, why

# ------------------------------------------------------------------------------------------------ recommendation
def recommend(own, comps, cv, st, ref_date):
    priced = [c for c in comps if c["state"] == "compared"]
    rec = {"action": "none", "target": None, "change": None, "reasoning": [], "guardrails": [], "blocked_by": None, "confidence": None}
    days = None
    inv = None
    if own["inv_date"]:
        try:
            inv = datetime.date.fromisoformat(own["inv_date"])
        except ValueError:
            inv = None
    if inv:
        days = (ref_date - inv).days
    aged = bool(days is not None and days >= st["aged_days"])
    if not own["price"]:
        rec["reasoning"].append("No published price (\"Call for price\"), so there is nothing to compare."); return rec, None, days
    if not priced:
        states = {c["state"] for c in comps}
        why = ("No competitor unit with the same year/make/model/trim" + (" and mileage band" if own["cond"] == "used" else "") + " was found in the latest read.")
        if "comp_no_price" in states:
            why = "A matching competitor unit exists but has no published price (\"Call for price\")."
        if "no_sticker" in states:
            why = "No sticker — can't verify: a same-trim rival car exists, but a window sticker is missing or unreadable, so options can't be compared. No gap, no suggestion. Check options manually."
        if "not_comparable" in states:
            nc = next(c for c in comps if c["state"] == "not_comparable")
            why = f"{nc['label']}: the closest same-trim rival car's window sticker differs from yours, so there is no true gap and no suggestion. See the line-by-line difference."
        rec["reasoning"].append(why); rec["action"] = "none"; return rec, None, days
    dec = min(priced, key=lambda c: c["gap_used"])
    g = dec["gap_used"]; p = own["price"]
    tol = max(st["tolerance_abs"], p * st["tolerance_pct"] / 100)
    conf = dec["confidence"]
    rec["confidence"] = conf
    fl_val, fl_why = floor_for(own, cv, st)
    ref = dec["ref"]
    src = f"{dec['name']} lists {ref['name']} at {money(ref['price'])} (read {short_ct(dec['captured_at'])})"
    kind = None
    if g < -tol:
        kind = "at_risk"
        d = -g
        pct = d / p * 100
        rec["reasoning"].append(f"{src}; you are {money(d)} higher ({pct:.1f}%)" + (" after adjusting for the MSRP difference" if dec["adj_note"] else "") + ".")
        if len(priced) > 1:
            rec["reasoning"].append("Cheapest of " + ", ".join(f"{c['name']} {money(c['gap_used'])}" for c in sorted(priced, key=lambda c: c["gap_used"])) + " (gap = competitor − you).")
        t_match = p + g - st["undercut_buffer"]
        t_split = p + g / 2
        if aged:
            action, target = "match", t_match
            rec["reasoning"].append(f"Aged unit: the dealer site's inventory date is {days} days ago (≥ {st['aged_days']}), so matching is preferred over a partial move.")
        elif pct > st["split_above_pct"]:
            action, target = "split", t_split
            rec["reasoning"].append(f"Gap is over {st['split_above_pct']:g}% of your price, so a split-the-difference step is suggested first ({money(t_split)}), then re-check after the next sync.")
        else:
            action, target = "match", t_match
            rec["reasoning"].append(f"Gap is within {st['split_above_pct']:g}% of your price, so matching is a small move.")
        maxdrop = p * (1 - st["max_step_pct"] / 100)
        if target < maxdrop:
            target = maxdrop; rec["guardrails"].append(f"Limited by your largest-single-drop rule ({st['max_step_pct']:g}%).")
        if fl_val is not None and target < fl_val:
            if fl_val >= p:
                rec["action"] = "hold"; rec["blocked_by"] = "floor"
                rec["guardrails"].append(f"Floor {money(fl_val)} ({fl_why}) is at or above your current price; no drop is allowed.")
                rec["reasoning"].append("Holding because of the floor; consider accepting the risk of losing this shopper or revisiting the floor.")
                return _fin(rec, own, cv, None, dec, kind, g, conf, days, aged, st)
            target = fl_val; rec["guardrails"].append(f"Limited by floor {money(fl_val)} ({fl_why}).")
            if abs(target - (p + g)) > 1:
                rec["reasoning"].append(f"The floor keeps you {money(target - (p + g))} above the competitor.")
        target = round(target)
        if target >= p:
            rec["action"] = "hold"; rec["blocked_by"] = "guardrail"; rec["reasoning"].append("Guardrails leave no room to move.")
            return _fin(rec, own, cv, None, dec, kind, g, conf, days, aged, st)
        rec.update(action=action, target=target)
        if conf == "low":
            rec["action"] = "review"; rec["reasoning"].append("Comparability is low (see flags), so verify equipment/condition before repricing. If equal, the suggested price above applies.")
    elif g > tol:
        kind = "room"
        room = g
        rec["reasoning"].append(f"{src}; you are {money(room)} lower ({room / p * 100:.1f}%)" + (" after adjusting for the MSRP difference" if dec["adj_note"] else "") + ".")
        if len(priced) > 1:
            rec["reasoning"].append("You are lower than all: " + ", ".join(f"{c['name']} {money(c['gap_used'])}" for c in sorted(priced, key=lambda c: c["gap_used"])) + " (gap = competitor − you).")
        if aged:
            rec["action"] = "hold"; rec["reasoning"].append(f"Holding: this unit has been in inventory {days} days (≥ {st['aged_days']}); aged units are not raised.")
        elif room < st["raise_min_gap"]:
            rec["action"] = "hold"; rec["reasoning"].append(f"Holding margin: room is below your {money(st['raise_min_gap'])} raise threshold.")
        else:
            target = p + room * st["raise_share_pct"] / 100
            target = round(target)
            if target <= p:
                rec["action"] = "hold"; rec["reasoning"].append("Raise guardrails leave no room.")
            else:
                rec.update(action="raise", target=target)
                rec["reasoning"].append(f"Suggested raise: {st['raise_share_pct']:g}% of the room, staying {money(p + room - target)} under the competitor.")
                if conf == "low":
                    rec["action"] = "review"; rec["reasoning"].append("Comparability is low (see flags); verify before raising.")
    else:
        rec["action"] = "hold"
        rec["reasoning"].append(f"{src}; the gap is {money(abs(g))}, inside your at-market tolerance ({money(tol)}). Hold.")
    return _fin(rec, own, cv, rec.get("target"), dec, kind, g, conf, days, aged, st)

def _fin(rec, own, cv, target, dec, kind, g, conf, days, aged, st):
    rec["target"] = target if rec["action"] in ("match", "split", "raise", "review") else None
    if rec["target"] is not None:
        rec["change"] = rec["target"] - own["price"]
    m = None
    if cv["eff_cost"] is not None:
        lab = "assumed" if cv["source"] == "assumed" else "from your entered cost"
        m = {"basis": lab, "assumed": cv["assumed"], "eff_cost": cv["eff_cost"], "gross_now": cv["gross_now"],
             "gross_after": None if rec["target"] is None else round(rec["target"] - cv["eff_cost"], 2)}
        if kind == "at_risk":
            m["gross_at_stake"] = max(0, cv["gross_now"]) if cv["gross_now"] is not None else None
        if kind == "room" and rec["target"]:
            m["extra_gross"] = rec["target"] - own["price"]
        if m["gross_after"] is not None and m["gross_after"] < 0:
            rec["guardrails"].append(f"After this move the unit would be {money(-m['gross_after'])} under cost ({lab}).")
    rec["margin"] = m
    opp = None
    if kind:
        opp = {"kind": kind, "dollars": round(abs(g), 2), "decisive_cid": dec["cid"], "decisive_name": dec["name"], "confidence": conf}
    return rec, opp, days

def short_ct(iso):
    d = parse_iso(iso)
    if not d:
        return "unknown time"
    try:
        from zoneinfo import ZoneInfo
        d = d.astimezone(ZoneInfo("America/Chicago"))
    except Exception:
        pass
    return d.strftime("%b %-d, %-I:%M %p") + " CT"

# ------------------------------------------------------------------------------------------------ analysis
def analyze(tid, saved_settings=None, costs=None):
    t = load_tenant(tid)
    if not t:
        return None
    st = S.merged(saved_settings)
    costs = costs or {}
    cfg = t["cfg"]
    own_doc = t["own"]
    ref_date = datetime.date.today()
    stores = [store_meta("own", cfg["store_name"], own_doc, st)] + [store_meta(cid, c["cfg"]["name"], c["doc"], st) for cid, c in t["comps"].items()]
    demo = bool(cfg.get("demo"))
    pairs_for_stk = [(u, compact(u, "own", cfg["store_name"], own_doc.get("captured_at"))) for u in own_doc.get("units", []) if u.get("vin")]
    own_units = [c for _, c in pairs_for_stk]
    comp_infos, comp_idx, comp_units = {}, {}, {}
    for cid, c in t["comps"].items():
        info = {"id": cid, "name": c["cfg"]["name"], "captured_at": c["doc"].get("captured_at")}
        comp_infos[cid] = info
        idx = {}
        cpairs = [(u, compact(u, cid, c["cfg"]["name"], c["doc"].get("captured_at"))) for u in c["doc"].get("units", []) if u.get("vin")]
        pairs_for_stk += cpairs
        cu = [x for _, x in cpairs]
        comp_units[cid] = cu
        for u in cu:
            if u["key"]:
                idx.setdefault((u["cond"], u["key"]), []).append(u)
            if u["lkey"]:
                idx.setdefault(("L", u["cond"], u["lkey"]), []).append(u)
        comp_idx[cid] = idx
    attach_stickers(pairs_for_stk, demo)
    rows = []
    for o in own_units:
        cv = cost_view(o, costs.get(o["vin"]), st)
        comps = [compare_pair(o, comp_idx[cid], comp_infos[cid], st) for cid in comp_infos]
        rec, opp, days = recommend(o, comps, cv, st, ref_date)
        flags = []
        if o["call_for_price"] or not o["price"]:
            flags.append({"code": "call_for_price", "text": "Call for price / no published price; excluded from comparison."})
        if o["above_msrp"]:
            flags.append({"code": "own_above_msrp", "text": f"Your advertised price is {money(o['price'] - o['msrp'])} above MSRP."})
        if o["in_transit"]:
            flags.append({"code": "own_in_transit", "text": "Your unit is listed as in transit."})
        if o["cond"] == "new" and (o["miles"] or 0) > 500:
            flags.append({"code": "new_with_miles", "text": f"Listed as new with {o['miles']:,} miles (demo/loaner?)."})
        if o["status"] and re.search(r"courtesy|fleet", o["status"], re.I):
            flags.append({"code": "special_stock", "text": f"Stock type: {o['status']}."})
        decisive = None
        cs = [c for c in comps if c["state"] == "compared"]
        if cs:
            decisive = min(cs, key=lambda c: c["gap_used"])
        states = {c["state"] for c in comps}
        position = "no_price" if not o["price"] else (None if cs else "not_comparable" if "not_comparable" in states else "unverified" if "no_sticker" in states else "no_comp")
        if position is None:
            g = decisive["gap_used"]; tol = max(st["tolerance_abs"], o["price"] * st["tolerance_pct"] / 100)
            position = "higher" if g < -tol else ("lower" if g > tol else "at_market")
        rows.append({
            "vin": o["vin"], "stock": o["stock"], "name": o["name"], "cond": o["cond"], "certified": o["certified"],
            "year": o["year"], "make": o["make"], "model": o["model"], "trim": o["trim"], "color": o["color"], "miles": o["miles"],
            "msrp": o["msrp"], "price": o["price"], "basis": o["basis"], "dealer_price": o["dealer_price"], "rebates": o["rebates"], "rebate_names": o["rebate_names"],
            "conditional": o["conditional"], "conditional_names": o["conditional_names"], "status": o["status"], "in_transit": o["in_transit"],
            "inv_date": o["inv_date"], "days": days, "photo": o["photo"], "url": o["url"], "captured_at": o["captured_at"],
            "last_changed": o["last_changed"], "first_seen": o["first_seen"], "history": _hist(o), "engine": o["engine"], "body": o["body"],
            "flags": flags, "comps": [_comp_out(c) for c in comps], "position": position,
            "gap": decisive["gap_used"] if decisive else None, "gap_raw": decisive["gap"] if decisive else None,
            "cheapest": ({"cid": decisive["cid"], "name": decisive["name"], "price": decisive["ref"]["price"], "confidence": decisive["confidence"], "lfl": decisive["lfl"]} if decisive else None),
            "confidence": decisive["confidence"] if decisive else None, "match_type": decisive["match_type"] if decisive else None,
            "cost": cv, "rec": rec, "opp": opp,
            "key": "|".join(str(x) for x in o["key"]) if o["key"] else None,
            "sticker": {"has": bool(o["stk"]), "src": o["stk_src"], "url": o["stk_url"], "title": (o["stk"] or {}).get("title"), "base_msrp": (o["stk"] or {}).get("base_msrp"),
                        "total_options": (o["stk"] or {}).get("total_options"), "lines": (o["stk"] or {}).get("lines") or [], "demo": bool((o["stk"] or {}).get("demo"))},
        })
    rows.sort(key=sort_key)
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    summary = summarize(rows, stores, cfg, st)
    return {"tenant": {"id": tid, "name": cfg["store_name"], "brands": cfg.get("brands"), "public": bool(cfg.get("public")),
                       "competitors": [{"id": c["id"], "name": c["name"], "site": c.get("website_url")} for c in cfg.get("competitors", [])]},
            "generated_at": now_iso(), "stores": stores, "summary": summary, "settings": st, "rows": rows,
            "definitions": DEFINITIONS}

DEFINITIONS = {
    "gap": "gap = competitor advertised price − your advertised price. Negative = competitor is cheaper (you are higher, at risk). Positive = you are lower (room to raise / hold margin).",
    "price": "Advertised price = the final advertised price the dealer's public site shows (with-fees stack incl. non-conditional rebates when published, otherwise the headline price). Conditional offers (military, first responder, etc.) are excluded and listed separately. Call-for-price units are excluded.",
    "new_match": "Strict window-sticker rule: a rival car counts only if its window sticker (Monroney label) shows the same model year, model, trim, engine/transmission and exactly the same option lines as yours (a paint line counts when it carries a price). Only then is a TRUE gap computed: rival price − your price. No MSRP normalization and no guessed option values.",
    "used_match": "Used: same strict sticker rule plus the same mileage band. Condition and history can still differ.",
    "not_comparable": "Not a match: the closest same-trim rival car's sticker differs (lines listed). No gap number and no suggestion.",
    "unverified": "No sticker — can't verify: a window sticker is missing or could not be read (the parsed option prices must add up to the label's own TOTAL OPTIONS). No gap and no suggestion.",
    "rank": "Ranking is by confidence tier (high, medium, low), then dollars of gap. There are no probabilities or lift estimates.",
    "margin": "Margin appears only where you entered a cost (or explicitly set an assumption, labeled 'assumed'). Gross = advertised price − (cost − holdback). It excludes taxes, add-ons, F&I and anything not on the advertised price.",
}

def _hist(o):
    out = []
    for h in (o["history"] or []):
        p = h.get("advertised_price_with_fees") or h.get("advertised_headline_price")
        if p:
            out.append({"at": h.get("at"), "price": p})
    if o["price"]:
        out.append({"at": o["captured_at"], "price": o["price"], "current": True})
    return out

def _comp_out(c):
    if c["state"] != "compared":
        return {k: c.get(k) for k in ("cid", "name", "captured_at", "state", "n_same", "n_priced", "band", "flags", "closest", "raw_gap", "sticker", "label", "missing", "n_no_sticker")}
    return c

def sort_key(r):
    o = r["opp"]
    if o:
        return (0 if o["kind"] == "at_risk" else 1, CONF_ORDER.get(o["confidence"], 3), -o["dollars"])
    return (2, 3, 0)

def summarize(rows, stores, cfg, st):
    n = len(rows)
    def cnt(f):
        return sum(1 for r in rows if f(r))
    by_cond = {}
    for c in ("new", "used"):
        rr = [r for r in rows if r["cond"] == c]
        by_cond[c] = {"units": len(rr), "priced": sum(1 for r in rr if r["price"]), "compared": sum(1 for r in rr if r["position"] in ("higher", "lower", "at_market")),
                      "higher": sum(1 for r in rr if r["position"] == "higher"), "lower": sum(1 for r in rr if r["position"] == "lower"),
                      "at_market": sum(1 for r in rr if r["position"] == "at_market"), "no_comp": sum(1 for r in rr if r["position"] == "no_comp"),
                      "no_price": sum(1 for r in rr if r["position"] == "no_price"),
                      "not_comparable": sum(1 for r in rr if r["position"] == "not_comparable"), "unverified": sum(1 for r in rr if r["position"] == "unverified")}
    costed = [r for r in rows if r["cost"]["eff_cost"] is not None]
    m = {"units_with_cost": len(costed), "units_with_entered_cost": sum(1 for r in rows if r["cost"]["source"] == "entered"),
         "units_total": n}
    if costed:
        m["gross_now_total"] = round(sum(r["cost"]["gross_now"] or 0 for r in costed), 2)
        m["gross_at_stake_total"] = round(sum((r["rec"]["margin"] or {}).get("gross_at_stake") or 0 for r in costed if r["position"] == "higher"), 2)
        m["extra_gross_total"] = round(sum((r["rec"]["margin"] or {}).get("extra_gross") or 0 for r in costed if r["rec"]["action"] == "raise"), 2)
    else:
        m["note"] = "No costs entered yet: margin is not shown. Add per-unit costs or set an explicit assumption in Settings."
    return {"units": n, "by_condition": by_cond,
            "actions": {a: cnt(lambda r, a=a: r["rec"]["action"] == a) for a in ("match", "split", "hold", "raise", "review", "none")},
            "at_risk_dollars_total": round(sum(r["opp"]["dollars"] for r in rows if r["opp"] and r["opp"]["kind"] == "at_risk"), 2),
            "room_dollars_total": round(sum(r["opp"]["dollars"] for r in rows if r["opp"] and r["opp"]["kind"] == "room"), 2),
            "margin": m,
            "freshness": worst_freshness(stores)}

def worst_freshness(stores):
    order = {"fresh": 0, "stale": 1, "very_stale": 2, "never": 3}
    w = max(stores, key=lambda s: order.get(s["state"], 3))
    oldest = min((s["captured_at"] for s in stores if s["captured_at"]), default=None)
    return {"state": w["state"], "worst_store": w["name"], "oldest_capture": oldest,
            "problems": [f"{s['name']}: {s['status']}" + (" (showing last good data)" if s["stale_flag"] else "") for s in stores if s["status"] not in ("ok", None) or s["stale_flag"]]}
