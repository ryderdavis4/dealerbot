"""Change detection from the synced inventory files. Real observed data only.

  * bootstrap: derive past price changes from each unit's stored price_history (values the syncs really captured)
  * diff: on every new capture, compare against the previous snapshot (new / removed / price / status / MSRP changes)
Noise control: moves smaller than the dealer's threshold (default max($200, 0.5%)) are logged with threshold_pass=false
and never alerted (a $122 change is typically a fee line, not a market move)."""
import os, json, hashlib
from .store import read_json, atomic_write, append_jsonl, read_jsonl, now_iso, DATA_ROOT, STATE_ROOT
from . import settings as S
from .analysis import TENANTS_DIR, eff_price, cond_class, unit_key, parse_iso

def _p(tid, name):
    return os.path.join(STATE_ROOT, tid, name)

def _passes(frm, to, st):
    if not frm or not to:
        return True
    d = abs(to - frm)
    return d >= max(st["event_min_abs"], frm * st["event_min_pct"] / 100)

def _eid(*parts):
    return hashlib.sha1("|".join(str(x) for x in parts).encode()).hexdigest()[:14]

def _snap_units(doc):
    out = {}
    for u in doc.get("units", []):
        v = u.get("vin")
        if not v:
            continue
        p, _ = eff_price(u)
        out[v] = {"p": p, "s": u.get("status"), "m": u.get("msrp"), "n": u.get("name"), "c": cond_class(u), "k": "|".join(map(str, unit_key(u) or ())) or None}
    return out

def _mk(store_id, store_name, vin, name, kind, frm, to, at, cond, key, source, st):
    e = {"id": _eid(store_id, vin, kind, at, frm, to), "at": at, "store_id": store_id, "store": store_name, "vin": vin, "name": name,
         "kind": kind, "from": frm, "to": to, "delta": (round(to - frm, 2) if (frm is not None and to is not None) else None),
         "cond": cond, "key": key, "source": source}
    e["threshold_pass"] = _passes(frm, to, st) if kind in ("price_drop", "price_rise") else True
    return e

def _retro(store_id, store_name, doc, st):
    ev = []
    for u in doc.get("units", []):
        h = u.get("price_history") or []
        if not h:
            continue
        seq = []
        for x in h:
            p = x.get("advertised_price_with_fees") or x.get("advertised_headline_price")
            seq.append((x.get("at"), p, x.get("status")))
        cp, _ = eff_price(u)
        seq.append((u.get("last_changed_at"), cp, u.get("status")))
        for i in range(1, len(seq)):
            (_, p0, s0), (at1, p1, s1) = seq[i - 1], seq[i]
            if p0 and p1 and p0 != p1:
                ev.append(_mk(store_id, store_name, u["vin"], u.get("name"), "price_drop" if p1 < p0 else "price_rise", p0, p1, at1, cond_class(u),
                              "|".join(map(str, unit_key(u) or ())) or None, "history", st))
    return ev

def ingest(tid, saved_settings=None):
    """Compare current files to the previous snapshot. Returns list of new events (also appended to events.jsonl)."""
    st = S.merged(saved_settings)
    d = os.path.join(TENANTS_DIR, tid)
    cfg = read_json(os.path.join(d, "config.json"))
    if not cfg:
        return []
    docs = {"own": (cfg["store_name"], read_json(os.path.join(d, "inventory.json"), {}) or {})}
    for c in cfg.get("competitors", []):
        docs[c["id"]] = (c["name"], read_json(os.path.join(d, "competitors", c["id"] + ".json"), {}) or {})
    snap_path = _p(tid, "snapshot.json")
    snap = read_json(snap_path)
    new_snap = {"tenant": tid, "stores": {}, "updated_at": now_iso()}
    seen = {e["id"] for e in read_jsonl(_p(tid, "events.jsonl"))}
    out = []
    def add(e):
        if e["id"] not in seen:
            seen.add(e["id"]); out.append(e)
    for sid, (name, doc) in docs.items():
        cap = doc.get("captured_at")
        cur = _snap_units(doc)
        new_snap["stores"][sid] = {"captured_at": cap, "status": doc.get("status"), "units": cur}
        prev = ((snap or {}).get("stores") or {}).get(sid)
        if prev is None:
            for e in _retro(sid, name, doc, st):
                add(e)
        elif prev.get("captured_at") != cap:
            pu = prev.get("units") or {}
            for v, c in cur.items():
                o = pu.get(v)
                if o is None:
                    add(_mk(sid, name, v, c["n"], "new_listing", None, c["p"], cap, c["c"], c["k"], "diff", st))
                    continue
                if o.get("p") and c["p"] and o["p"] != c["p"]:
                    add(_mk(sid, name, v, c["n"], "price_drop" if c["p"] < o["p"] else "price_rise", o["p"], c["p"], cap, c["c"], c["k"], "diff", st))
                elif (o.get("p") is None) != (c["p"] is None):
                    add(_mk(sid, name, v, c["n"], "price_appeared" if c["p"] else "price_removed", o.get("p"), c["p"], cap, c["c"], c["k"], "diff", st))
                if (o.get("s") or None) != (c["s"] or None):
                    add(_mk(sid, name, v, c["n"], "status_change", o.get("s"), c["s"], cap, c["c"], c["k"], "diff", st))
                    out[-1]["from"], out[-1]["to"], out[-1]["delta"] = o.get("s"), c["s"], None
            if doc.get("units"):   # never treat a failed/empty read as "everything was removed"
                for v, o in pu.items():
                    if v not in cur:
                        add(_mk(sid, name, v, o.get("n"), "removed", o.get("p"), None, cap, o.get("c"), o.get("k"), "diff", st))
        # sync health
        la = doc.get("last_attempt")
        if la and la.get("status") not in (None, "ok"):
            add({"id": _eid(sid, "sync", la.get("at")), "at": la.get("at"), "store_id": sid, "store": name, "vin": None, "name": None, "kind": "sync_problem",
                 "from": None, "to": None, "delta": None, "cond": None, "key": None, "source": "sync", "threshold_pass": True,
                 "detail": f"{la.get('status')}: " + "; ".join((la.get("errors") or [])[:2])[:300]})
    for e in out:
        append_jsonl(_p(tid, "events.jsonl"), e)
    atomic_write(snap_path, new_snap)
    return out

def read_events(tid, since_iso=None, kinds=None, limit=500, only_significant=False):
    ev = read_jsonl(_p(tid, "events.jsonl"))
    if since_iso:
        ev = [e for e in ev if (e.get("at") or "") >= since_iso]
    if kinds:
        ev = [e for e in ev if e["kind"] in kinds]
    if only_significant:
        ev = [e for e in ev if e.get("threshold_pass")]
    ev.sort(key=lambda e: e.get("at") or "", reverse=True)
    return ev[:limit]
