"""Self-serve competitive-pricing setup for a signed-up store: own website / inventory source, rival dealer websites, per-site sync
status with plain-English failure reasons, and the sync job state. Reads are public pages only (robots.txt + crawl delay via netguard).
Nothing here sends anything to anyone."""
import os, re, datetime
from ..pricing.store import read_json, atomic_write, now_iso, lock
from ..pricing import analysis as A
from .. import engine

MAX_RIVALS = 5
NAME_RE = re.compile(r"^[\w .,&'()/+-]{1,80}$", re.U)
SUPPORTED = [
    {"platform": "dealeron", "label": "DealerOn", "how": "Full new and used inventory from the site's search pages (prices, MSRP, rebates as published)."},
    {"platform": "dealer.com", "label": "Dealer.com", "how": "Vehicle pages listed in the site's sitemap.xml, read from their schema.org Vehicle data (up to 60 vehicle pages per read)."},
    {"platform": "dealerinspire", "label": "Dealer Inspire", "how": "Same as Dealer.com: sitemap vehicle pages with schema.org Vehicle data (up to 60 per read)."},
    {"platform": "generic", "label": "Other platforms", "how": "Works when the site lists vehicle pages (with the VIN in the address) in sitemap.xml and those pages carry schema.org Vehicle data. Otherwise use a CSV feed for your own store, or pick a rival site that publishes it."},
]

class RErr(Exception):
    def __init__(self, code, msg, details=None): self.code, self.msg, self.details = code, msg, details

def _tdir(tid): return os.path.join(A.TENANTS_DIR, tid)
def _cfgp(tid): return os.path.join(_tdir(tid), "config.json")

def explain(status, errors, platform):
    """Plain-English reasons for a site's last read. Built only from the recorded errors."""
    out = []
    for e in (errors or [])[:6]:
        s = str(e)
        if "robots.txt disallows" in s:
            out.append("The site's robots.txt asks automated readers not to open this page, so Dealer Bot did not read it (" + s.split("robots.txt disallows", 1)[1].strip()[:80] + ").")
        elif s.startswith("blocked:") or "Address not allowed" in s:
            out.append("The address was refused by our safety checks (private network, bad scheme or login in the URL): " + s[:120])
        elif "no vehicle detail URLs found in sitemap" in s or "no inventory could be read" in s:
            out.append(f"No readable inventory found (platform detected: {platform or 'unknown'}). Supported: DealerOn sites, and sites whose sitemap.xml lists vehicle pages with schema.org Vehicle data. "
                       "For your own store, use a CSV feed or upload; for a rival, try that dealer's main site address or another rival.")
        elif s.startswith("sitemap:"):
            out.append("Could not read the site's sitemap.xml: " + s[8:].strip()[:120])
        elif s.startswith("partial:"):
            out.append("Partial read: " + s[8:].strip()[:140] + ". The rest is read on the next sync.")
        elif s.startswith("fetch error:") or "HTTP" in s or "timed out" in s.lower():
            out.append("Could not reach the site: " + s.replace("fetch error:", "").strip()[:140])
        elif s.startswith("internal error"):
            out.append("The read failed on our side (" + s[:100] + "). Try again later; if it repeats, tell Dealer Bot support.")
        else:
            out.append(s[:160])
    if status == "needs_feed" and not out:
        out.append("No inventory could be read from the public site. Use a CSV feed or upload for your own store.")
    return out

def job_state(cfg):
    from .. import jobsvc
    jid = cfg.get("last_job_id")
    j = jobsvc.load_job(jid) if jid else None
    if not j: return None
    return {"job_id": j["job_id"], "status": j.get("status"), "message": j.get("message"), "created_at": j.get("created_at"),
            "finished_at": j.get("finished_at"), "stores_total": (j.get("progress") or {}).get("stores_total"),
            "stores_done": (j.get("progress") or {}).get("stores_done"), "detail": ((j.get("progress") or {}).get("detail") or [])[:8]}

def job_running(cfg):
    j = job_state(cfg)
    return j if j and j["status"] in ("queued", "running") else None

def sites(tid):
    """Own store + every configured rival, merged with the last sync results."""
    cfg = read_json(_cfgp(tid), {}) or {}
    status = read_json(os.path.join(_tdir(tid), "status.json"), {}) or {}
    res = status.get("stores") or {}
    inv = read_json(os.path.join(_tdir(tid), "inventory.json"), {}) or {}
    def row(sid, name, url, doc, r, kind):
        st = r.get("status") or ("ok" if doc.get("units") else "never_synced")
        errs = list(r.get("errors") or doc.get("errors") or [])
        platform = r.get("platform") or (doc.get("store") or {}).get("platform")
        return {"id": sid, "kind": kind, "name": name, "website_url": url, "platform": platform, "status": st,
                "units": (doc.get("counts") or {}).get("total") if doc else None, "priced_units": (doc.get("counts") or {}).get("with_price") if doc else None,
                "captured_at": doc.get("captured_at") if doc else None, "stale": bool(doc.get("stale")) if doc else False,
                "requests_made": r.get("requests_made"), "duration_s": r.get("duration_s"),
                "errors": errs[:5], "reasons": explain(st, errs, platform), "tag": "ACTUAL"}
    own_csv = cfg.get("own_feed") == "csv"
    own = row("own", cfg.get("store_name"), cfg.get("website_url"), inv, {} if own_csv else (res.get("own") or {}), "own")
    own["source"] = "csv" if own_csv else "website"
    if own_csv:
        own["status"] = "ok" if inv.get("units") else "never_synced"; own["reasons"] = []; own["errors"] = []
        own["note"] = "Inventory comes from your CSV feed / upload; your website is not re-read. Use “Read my website now” to switch back to the website."
    rivals = []
    for c in cfg.get("competitors", []):
        cd = read_json(os.path.join(_tdir(tid), "competitors", c["id"] + ".json"), {}) or {}
        rivals.append(row(c["id"], c["name"], c.get("website_url"), cd, res.get(c["id"]) or {}, "rival"))
    m = read_json(os.path.join(_tdir(tid), "matches.json"), {}) or {}
    pairs = {x.get("competitor_id"): {"matched_models": x.get("matched_models"), "priced_pairs": x.get("priced_pairs")} for x in m.get("competitors", [])}
    for r in rivals: r["matches"] = pairs.get(r["id"])
    return {"own": own, "rivals": rivals, "max_rivals": MAX_RIVALS, "job": job_state(cfg), "last_run_finished": status.get("last_run_finished"),
            "supported_platforms": SUPPORTED,
            "polite": "Each read is a normal public page request with an identifiable User-Agent, honors robots.txt and the site's Crawl-delay (minimum 3 s between requests) and is capped at 120 requests per site."}

def add_rival(ctx, body, audit):
    from ..netguard import validate_url, Blocked
    url = str(body.get("website_url") or "").strip()
    name = re.sub(r"\s+", " ", str(body.get("name") or "").strip())
    extra = set(body) - {"website_url", "name", "brands"}
    errs = []
    if extra: errs.append("unknown fields: " + ", ".join(sorted(extra))[:80])
    if url and not re.match(r"^https?://", url, re.I): url = "https://" + url
    if not url: errs.append("website_url: the rival dealer's website address is required")
    else:
        try: validate_url(url)
        except Blocked as e: errs.append(f"website_url: {e}")
        except Exception: errs.append("website_url: invalid address")
        if "@" in url.split("//", 1)[-1].split("/")[0]: errs.append("website_url: do not put a login in the address")
    if not name and url:
        name = re.sub(r"^www\.", "", url.split("//", 1)[-1].split("/")[0]).split(".")[0][:60] or "Rival"
    if name and not NAME_RE.match(name): errs.append("name: letters, numbers, spaces and basic punctuation, up to 80")
    brands = body.get("brands")
    if brands is not None and (not isinstance(brands, list) or len(brands) > 10 or not all(isinstance(b, str) and re.match(r"^[\w .&'-]{1,40}$", b.strip()) for b in brands)):
        errs.append("brands: list of up to 10 short names")
    if errs: raise RErr(400, "validation failed", errs)
    with lock():
        cfg = read_json(_cfgp(ctx.tid), {}) or {}
        comps = cfg.setdefault("competitors", [])
        if len(comps) >= MAX_RIVALS: raise RErr(409, f"Up to {MAX_RIVALS} rival sites per store. Remove one first.")
        site = engine.normalize_site(url)
        if site == engine.normalize_site(cfg.get("website_url") or "https://x.invalid/"): raise RErr(400, "validation failed", ["website_url: that is your own website"])
        if any(engine.normalize_site(c.get("website_url") or "") == site for c in comps): raise RErr(409, "That rival site is already on your list.")
        used = {c["id"] for c in comps} | {"own"}
        cid = engine.slugify(name)
        while cid in used: cid += "-2"
        comp = {"id": cid, "name": name, "website_url": site, "brands": [b.strip() for b in brands] if brands else (cfg.get("brands") or []), "added_at": now_iso(), "added_by": ctx.actor}
        comps.append(comp)
        atomic_write(_cfgp(ctx.tid), cfg)
    audit("pricing.rival_added", cid, {"site": site})
    return comp

def remove_rival(ctx, cid, audit):
    with lock():
        cfg = read_json(_cfgp(ctx.tid), {}) or {}
        comps = cfg.get("competitors", [])
        keep = [c for c in comps if c["id"] != cid]
        if len(keep) == len(comps): raise RErr(404, "rival not found")
        cfg["competitors"] = keep
        atomic_write(_cfgp(ctx.tid), cfg)
        for p in (os.path.join(_tdir(ctx.tid), "competitors", cid + ".json"),):
            if re.match(r"^[a-z0-9-]{1,60}$", cid) and os.path.exists(p): os.remove(p)
        m = read_json(os.path.join(_tdir(ctx.tid), "matches.json"), None)
        if m:
            m["competitors"] = [x for x in m.get("competitors", []) if x.get("competitor_id") != cid]
            atomic_write(os.path.join(_tdir(ctx.tid), "matches.json"), m)
    audit("pricing.rival_removed", cid, {})
    return {"removed": cid}

def set_own_website(ctx, url):
    """Primary website change from the Connect panel: updates the sync config and the account row."""
    with lock():
        cfg = read_json(_cfgp(ctx.tid), {}) or {}
        site = engine.normalize_site(url)
        if site != cfg.get("website_url"):
            cfg["website_url"] = site; atomic_write(_cfgp(ctx.tid), cfg)
            try:
                from .. import db
                db.run("UPDATE tenants SET website=? WHERE id=?", (site, ctx.tid))
            except Exception:
                pass
    return site

def use_website(ctx):
    """Explicit 'Read my website now': switch the own-inventory source back to the public website."""
    with lock():
        cfg = read_json(_cfgp(ctx.tid), {}) or {}
        if cfg.get("own_feed"):
            cfg.pop("own_feed", None); atomic_write(_cfgp(ctx.tid), cfg)

def never_read(tid):
    cfg = read_json(_cfgp(tid), {}) or {}
    return [c["id"] for c in cfg.get("competitors", []) if not os.path.exists(os.path.join(_tdir(tid), "competitors", c["id"] + ".json"))]
