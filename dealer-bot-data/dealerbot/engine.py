"""Config-driven, tenant-aware inventory + competitor price sync (no dealer-specific code here)."""
import os, json, re, time, datetime, hashlib, tempfile, shutil, secrets, urllib.parse, traceback
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from .netguard import Fetcher, FetchError, Blocked, validate_url
from .adapters import detect_platform, dealeron_sync, generic_sync, now_iso

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TENANTS = os.environ.get("DEALERBOT_TENANTS_DIR", os.path.join(ROOT, "tenants"))
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,63}$")
PRICE_FIELDS = ("msrp", "dealer_price", "advertised_price_with_fees", "advertised_headline_price", "conditional_total", "status")
MAX_REQUESTS_PER_STORE = 120

def atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, indent=1, default=str)
        f.flush(); os.fsync(f.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)

def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:48] or "store"

def tenant_dir(tid):
    if not ID_RE.match(tid or ""):
        raise ValueError("bad tenant id")
    return os.path.join(TENANTS, tid)

def normalize_site(url):
    p = urllib.parse.urlsplit(url.strip())
    return f"{p.scheme}://{p.netloc.lower()}/"

def new_tenant_id():
    return "t_" + secrets.token_hex(12)

def create_tenant(store_name, website_url, brands, competitors, tid=None, public=False, created_by=None):
    tid = tid or new_tenant_id()
    d = tenant_dir(tid)
    comps, used = [], set()
    for c in competitors:
        cid = slugify(c.get("id") or c["name"])
        while cid in used:
            cid += "-2"
        used.add(cid)
        comps.append({"id": cid, "name": c["name"], "website_url": normalize_site(c["website_url"]), "brands": c.get("brands") or brands})
    cfg = {"id": tid, "store_name": store_name, "website_url": normalize_site(website_url), "brands": brands,
           "platform": None, "competitors": comps, "created_at": now_iso(), "public": public}
    if created_by:
        cfg["created_by_ip_hash"] = hashlib.sha256(created_by.encode()).hexdigest()[:16]
    os.makedirs(os.path.join(d, "competitors"), exist_ok=True)
    atomic_write(os.path.join(d, "config.json"), cfg)
    return cfg

def load_config(tid):
    return read_json(os.path.join(tenant_dir(tid), "config.json"))

def list_tenants():
    out = []
    if os.path.isdir(TENANTS):
        for tid in sorted(os.listdir(TENANTS)):
            if ID_RE.match(tid):
                c = load_config(tid)
                if c:
                    out.append(c)
    return out

# ----------------------------------------------------------------------------------------------------------
def _fingerprint(u):
    return hashlib.sha1(json.dumps([u.get(k) for k in PRICE_FIELDS], default=str).encode()).hexdigest()[:12]

def sync_store(name, website_url, out_path, include_used=True, progress_path=None, max_requests=MAX_REQUESTS_PER_STORE):
    """Fetch one store's full public inventory and write it atomically to out_path. Returns summary dict."""
    t0 = time.time()
    logs = []
    def log(m):
        logs.append(f"{now_iso()} {m}")
    def progress(m):
        log(m)
        if progress_path:
            try:
                atomic_write(progress_path, {"store": name, "message": m, "at": now_iso()})
            except Exception:
                pass
    prev = read_json(out_path, {}) or {}
    prev_units = {u["vin"]: u for u in prev.get("units", []) if u.get("vin")}
    fetch = Fetcher(max_requests=max_requests, log=log)
    errors, units, platform, status = [], [], None, "ok"
    base = normalize_site(website_url)
    try:
        final, home = fetch.get_text(base)
        base = normalize_site(final)
        platform = detect_platform(home)
        progress(f"platform detected: {platform}")
        if platform == "dealeron":
            units, errs, _ = dealeron_sync(fetch, base, include_used=include_used, progress=progress, log=log)
        else:
            units, errs, _ = generic_sync(fetch, base, progress=progress, log=log)
        errors += errs
    except Blocked as e:
        errors.append(f"blocked: {e}"); status = "blocked"
    except FetchError as e:
        errors.append(f"fetch error: {e}"); status = "error"
    except Exception as e:
        errors.append(f"internal error: {type(e).__name__}: {e}"); status = "error"
    # de-dup by VIN, keep first
    seen, dedup = set(), []
    for u in units:
        if u["vin"] not in seen:
            seen.add(u["vin"]); dedup.append(u)
    units = dedup
    if status == "ok":
        if not units:
            status = "needs_feed" if platform != "dealeron" else "error"
            errors.append("no inventory could be read from the public site" + (f" (platform: {platform}; no supported inventory source found — a feed is needed)" if platform != "dealeron" else ""))
        elif errors:
            status = "partial"
    changes = {"new": 0, "changed": 0, "unchanged": 0, "removed": 0}
    run_at = now_iso()
    for u in units:
        fp = _fingerprint(u)
        p = prev_units.get(u["vin"])
        u["fingerprint"] = fp
        if not p:
            u["first_seen_at"], u["last_changed_at"], u["price_history"] = run_at, run_at, []
            changes["new"] += 1
        else:
            u["first_seen_at"] = p.get("first_seen_at", run_at)
            hist = list(p.get("price_history", []))
            if p.get("fingerprint") != fp:
                hist.append({"at": p.get("captured_at"), **{k: p.get(k) for k in PRICE_FIELDS}})
                u["last_changed_at"] = run_at
                changes["changed"] += 1
            else:
                u["last_changed_at"] = p.get("last_changed_at", run_at)
                changes["unchanged"] += 1
            u["price_history"] = hist[-20:]
    changes["removed"] = len(set(prev_units) - seen) if units else 0
    if status in ("error", "blocked", "needs_feed") and prev_units:
        # keep last good data, mark stale
        doc = dict(prev); doc["stale"] = True; doc["last_attempt"] = {"at": run_at, "status": status, "errors": errors}
        atomic_write(out_path, doc)
    else:
        counts = {"total": len(units), "new": sum(u.get("condition") == "new" for u in units),
                  "used": sum(u.get("condition") == "used" for u in units),
                  "with_price": sum(bool(u.get("advertised_price_with_fees") or u.get("advertised_headline_price")) for u in units)}
        doc = {"store": {"name": name, "website_url": base, "platform": platform}, "captured_at": run_at,
               "status": status, "counts": counts, "changes": changes, "errors": errors, "stale": False,
               "requests_made": fetch.requests, "duration_s": round(time.time() - t0, 1), "units": units}
        atomic_write(out_path, doc)
    return {"name": name, "website_url": base, "platform": platform, "status": status, "errors": errors,
            "counts": doc.get("counts"), "changes": changes, "captured_at": run_at, "requests_made": fetch.requests,
            "duration_s": round(time.time() - t0, 1), "log_tail": logs[-15:]}

# ----------------------------------------------------------------------------------------------------------
def _key(u):
    return (int(u["year"]) if str(u.get("year") or "").isdigit() else None, (u.get("make") or "").strip().lower(),
            (u.get("model") or "").strip().lower(), (u.get("trim") or "").strip().lower())

def _summary(u):
    keys = ("vin", "stock_number", "year", "make", "model", "trim", "exterior_color", "msrp", "dealer_price",
            "advertised_price_with_fees", "advertised_headline_price", "advertised_headline_label", "rebates_included",
            "conditional_offers", "detail_url", "photo_url", "captured_at")
    return {k: u.get(k) for k in keys}

def compute_matches(own_doc, comp_doc, own_name, comp_name, condition="new"):
    def group(doc):
        g = {}
        for u in (doc or {}).get("units", []):
            if condition and u.get("condition") != condition:
                continue
            k = _key(u)
            if not k[0] or not k[2] or not k[3]:
                continue
            g.setdefault(k, []).append(u)
        return g
    go, gc = group(own_doc), group(comp_doc)
    pairs = []
    for k in sorted(set(go) & set(gc), key=lambda x: (x[1], x[2], x[3], x[0])):
        def best(us, field):
            p = [u for u in us if u.get(field)]
            return min(p, key=lambda u: u[field]) if p else None
        basis = "advertised_price_with_fees"
        o, c = best(go[k], basis), best(gc[k], basis)
        if not (o and c):
            basis = "advertised_headline_price"
            o, c = best(go[k], basis), best(gc[k], basis)
        entry = {"year": k[0], "make": (go[k][0].get("make")), "model": go[k][0].get("model"), "trim": go[k][0].get("trim"),
                 "own_units": len(go[k]), "competitor_units": len(gc[k]),
                 "own_priced_units": sum(bool(u.get("advertised_price_with_fees")) for u in go[k]),
                 "competitor_priced_units": sum(bool(u.get("advertised_price_with_fees")) for u in gc[k])}
        if o and c:
            entry.update({"price_basis": basis, "own": _summary(o), "competitor": _summary(c),
                          "gap": round(c[basis] - o[basis], 2),
                          "msrp_gap": round(c["msrp"] - o["msrp"], 2) if o.get("msrp") and c.get("msrp") else None,
                          "like_for_like": bool(o.get("msrp") and c.get("msrp") and o["msrp"] == c["msrp"])})
        else:
            entry.update({"price_basis": None, "own": _summary(o) if o else None, "competitor": _summary(c) if c else None,
                          "gap": None, "msrp_gap": None, "like_for_like": False,
                          "note": "no published price on one or both sides (e.g. 'Call For Price')"})
        pairs.append(entry)
    priced = [p for p in pairs if p["gap"] is not None]
    return {"own_store": own_name, "competitor_store": comp_name, "condition": condition, "generated_at": now_iso(),
            "gap_definition": "competitor price - own price (negative = competitor is cheaper)",
            "matched_models": len(pairs), "priced_pairs": len(priced),
            "competitor_lower_count": sum(p["gap"] < 0 for p in priced),
            "own_lower_count": sum(p["gap"] > 0 for p in priced), "pairs": pairs}

def _store_job(args):
    return sync_store(*args)

def sync_tenant(tid, include_used=True, parallel="process", progress_cb=None):
    cfg = load_config(tid)
    if not cfg:
        raise ValueError("unknown tenant")
    d = tenant_dir(tid)
    os.makedirs(os.path.join(d, "competitors"), exist_ok=True)
    own_tmp = os.path.join(d, ".inventory.sync.json")   # own site is read into a temp file; it only replaces inventory.json if the dealer did not upload a CSV meanwhile
    jobs = [] if cfg.get("own_feed") == "csv" else [("own", cfg["store_name"], cfg["website_url"], own_tmp)]   # store on an uploaded CSV feed: only rivals are re-read
    if jobs:   # seed the temp file with the current inventory so change tracking (new/changed/removed) and stale-keeping still work
        inv = os.path.join(d, "inventory.json")
        if os.path.exists(inv): shutil.copyfile(inv, own_tmp)
        elif os.path.exists(own_tmp): os.remove(own_tmp)
    for c in cfg["competitors"]:
        jobs.append((c["id"], c["name"], c["website_url"], os.path.join(d, "competitors", c["id"] + ".json")))
    started = now_iso()
    Pool = ProcessPoolExecutor if parallel == "process" else ThreadPoolExecutor
    results = {}
    with Pool(max_workers=max(1, len(jobs))) as ex:
        futs = {ex.submit(_store_job, (name, url, path, include_used, os.path.join(d, f".progress-{sid}.json"))): sid
                for sid, name, url, path in jobs}
        for f, sid in futs.items():
            try:
                results[sid] = f.result()
            except Exception as e:
                results[sid] = {"status": "error", "errors": [f"{type(e).__name__}: {e}"]}
            if progress_cb:
                progress_cb(sid, results[sid])
    fresh0 = load_config(tid) or cfg
    if os.path.exists(own_tmp):
        if fresh0.get("own_feed") == "csv":
            os.remove(own_tmp)        # dealer uploaded their inventory CSV while the website was being read: keep the upload
            results.pop("own", None)
        else:
            os.replace(own_tmp, os.path.join(d, "inventory.json"))
    own_doc = read_json(os.path.join(d, "inventory.json"), {})
    # re-read the config: the dealer may have added/removed rivals while this sync ran (never overwrite their edits)
    fresh = load_config(tid) or cfg
    if own_doc.get("store", {}).get("platform") and fresh.get("own_feed") != "csv":
        fresh["platform"] = own_doc["store"]["platform"]
    for c in fresh.get("competitors", []):
        cd = read_json(os.path.join(d, "competitors", c["id"] + ".json"), {})
        if cd: c["platform"] = (cd.get("store") or {}).get("platform")
    atomic_write(os.path.join(d, "config.json"), fresh)
    cfg = fresh
    matches = {"tenant": tid, "generated_at": now_iso(), "competitors": []}
    for c in cfg["competitors"]:
        cd = read_json(os.path.join(d, "competitors", c["id"] + ".json"), {})
        m = compute_matches(own_doc, cd, cfg["store_name"], c["name"])
        m["competitor_id"] = c["id"]
        matches["competitors"].append(m)
    atomic_write(os.path.join(d, "matches.json"), matches)
    own_status = results.get("own", {}).get("status")
    overall = own_status if own_status in ("needs_feed", "blocked", "error") else (
        "partial" if any(r.get("status") != "ok" for r in results.values()) else "ok")
    status = {"tenant": tid, "last_run_started": started, "last_run_finished": now_iso(), "status": overall,
              "stores": results, "matched_models": sum(m["matched_models"] for m in matches["competitors"]),
              "priced_pairs": sum(m["priced_pairs"] for m in matches["competitors"])}
    atomic_write(os.path.join(d, "status.json"), status)
    if os.environ.get("DEALERBOT_STICKERS", "1") == "1":
        try:   # window stickers for the strict equipment match (cached per VIN; only cars with a same-trim counterpart)
            from .pricing import stickers as _stk
            comp_lists = [(read_json(os.path.join(d, "competitors", c["id"] + ".json"), {}) or {}).get("units", []) for c in cfg["competitors"]]
            status["stickers"] = _stk.sync_for_tenant(own_doc.get("units", []), comp_lists)
            atomic_write(os.path.join(d, "status.json"), status)
        except Exception as e:
            status["stickers"] = {"error": f"{type(e).__name__}: {e}"[:200]}
            atomic_write(os.path.join(d, "status.json"), status)
    for sid, *_ in jobs:
        try:
            os.remove(os.path.join(d, f".progress-{sid}.json"))
        except OSError:
            pass
    return status
