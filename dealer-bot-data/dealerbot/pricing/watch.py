#!/usr/bin/env python3
"""Watcher: runs change detection whenever a tenant's synced inventory files change (checked every 60 s) and logs a
freshness alert if the 6-hour resync has not produced data recently. It only READS the synced files; it never crawls."""
import os, sys, time, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from dealerbot.pricing import events, analysis, store
from dealerbot.pricing.store import read_json, now_iso

def tenants():
    out = []
    if os.path.isdir(analysis.TENANTS_DIR):
        for tid in sorted(os.listdir(analysis.TENANTS_DIR)):
            p = os.path.join(analysis.TENANTS_DIR, tid, "config.json")
            if os.path.exists(p):
                out.append(tid)
    return out

def sig(tid):
    d = os.path.join(analysis.TENANTS_DIR, tid)
    s = []
    for root, _, files in os.walk(d):
        for f in files:
            if f.endswith(".json") and not f.startswith("."):
                try: s.append((f, os.stat(os.path.join(root, f)).st_mtime))
                except OSError: pass
    return tuple(sorted(s))

CATCHUP_AFTER_H = float(os.environ.get("PRICING_CATCHUP_AFTER_HOURS", "7"))   # 6 h loop + 1 h slack
LOCK = os.path.join(store.STATE_ROOT, ".catchup.lock")
_last_catchup = [0.0]

def newest_capture_age_h(tid):
    """Age in hours of the OLDEST store capture for a public tenant (None if never)."""
    import datetime
    d = os.path.join(analysis.TENANTS_DIR, tid)
    docs = [read_json(os.path.join(d, "inventory.json"), {}) or {}]
    cfg = read_json(os.path.join(d, "config.json"), {}) or {}
    for c in cfg.get("competitors", []):
        docs.append(read_json(os.path.join(d, "competitors", c["id"] + ".json"), {}) or {})
    ages = []
    for doc in docs:
        t = analysis.parse_iso(doc.get("captured_at"))
        ages.append(None if not t else (datetime.datetime.now().astimezone() - t).total_seconds() / 3600)
    return None if any(a is None for a in ages) else max(ages)

def catch_up(dry_run=False):
    """If the 6-hour resync loop missed a run (box paused, loop died), run the SAME sync script for overdue PUBLIC demo tenants.
    Same robots.txt / Crawl-delay handling as the loop (netguard). Guarded by a file lock so it can't overlap itself, and by a
    30-minute cooldown. Platform (signed-up) tenants are re-synced by the platform scheduler, not here."""
    import fcntl, subprocess, time as _t
    overdue = []
    for tid in tenants():
        cfg = read_json(os.path.join(analysis.TENANTS_DIR, tid, "config.json"), {}) or {}
        if not cfg.get("public"):
            continue
        a = newest_capture_age_h(tid)
        if a is not None and a > CATCHUP_AFTER_H:
            overdue.append((tid, round(a, 1)))
    if not overdue or dry_run:
        return overdue
    if _t.time() - _last_catchup[0] < 1800:
        return overdue
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    with open(LOCK, "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return overdue
        _last_catchup[0] = _t.time()
        print(now_iso(), "catch-up sync for overdue tenants:", overdue, flush=True)
        root = os.path.dirname(analysis.TENANTS_DIR)
        subprocess.run([sys.executable, os.path.join(root, "sync", "sync_inventory.py"), "--all", "--public-only"], cwd=root,
                       stdout=open(os.path.join(root, "sync", "sync.log"), "a"), stderr=subprocess.STDOUT, timeout=1800)
        fcntl.flock(f, fcntl.LOCK_UN)
    return overdue

def stale_alerts(last_alert):
    """Append one 'stale_data' event per tenant per stale episode (not per minute)."""
    for tid in tenants():
        a = newest_capture_age_h(tid)
        if a is not None and a > 14:
            if last_alert.get(tid) is None:
                store.append_jsonl(os.path.join(store.STATE_ROOT, tid, "events.jsonl"),
                                   {"id": "stale-" + tid + "-" + now_iso(), "at": now_iso(), "store_id": "all", "store": "all stores", "vin": None, "name": None, "kind": "sync_problem",
                                    "from": None, "to": None, "delta": None, "cond": None, "key": None, "source": "watcher", "threshold_pass": True,
                                    "detail": f"Data is {a:.1f} h old; the 6-hour resync has not produced a fresh read."})
                last_alert[tid] = now_iso()
        else:
            last_alert[tid] = None

def run_once(last):
    changed = []
    for tid in tenants():
        try:
            sg = sig(tid)
            if last.get(tid) != sg:
                new = events.ingest(tid, (read_json(os.path.join(store.STATE_ROOT, tid, "scopes", "main", "settings.json"), {}) or {}))
                last[tid] = sg
                if new:
                    changed.append((tid, len(new), sum(1 for e in new if e.get("threshold_pass"))))
        except Exception as e:
            print(now_iso(), "watch error", tid, type(e).__name__, e, flush=True)
    return changed

if __name__ == "__main__":
    once = "--once" in sys.argv
    last = {}
    la = {}
    if "--dry-run-catchup" in sys.argv:
        print("overdue:", catch_up(dry_run=True)); sys.exit(0)
    print(now_iso(), "pricing watcher start", flush=True)
    while True:
        try:
            stale_alerts(la)
            if not once and os.environ.get("PRICING_CATCHUP", "1") == "1":
                catch_up()
        except Exception as e:
            print(now_iso(), "watch catchup error", type(e).__name__, e, flush=True)
        for tid, n, sig_n in run_once(last):
            print(now_iso(), f"{tid}: {n} new events ({sig_n} above alert threshold)", flush=True)
        if once:
            break
        time.sleep(60)
