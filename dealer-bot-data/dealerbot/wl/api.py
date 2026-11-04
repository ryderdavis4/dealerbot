"""/api/wl/*  White-label platform API. Every /api/wl/t/<tid>/... route resolves the tenant from the request's credential
(auth.resolve) before touching any data; all reads/writes go through store.* with that one validated tenant id."""
import os, re, json, time, threading, hashlib, urllib.parse, traceback, collections
from . import store, auth, connections, workers, billing, usage, crypto, presets, twofa, brandscan, inventory

MAX_JSON = 16 * 1024
MAX_LOGO = 300 * 1024
MAX_FEED_JSON = 6 * 1024 * 1024        # inventory file text sent as JSON
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
HOST_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
TEXT = re.compile(r"^[\w .,&'()/+:#-]{1,120}$", re.U)
LOGO_MAGIC = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "image/webp": b"RIFF"}
_rl = collections.defaultdict(list); _rl_lock = threading.Lock()
SIGNUPS_PER_IP_HOUR, SIGNUPS_GLOBAL_HOUR = 3, 30

class HErr(Exception):
    def __init__(self, code, msg, details=None): self.code, self.msg, self.details = code, msg, details

def _send(h, code, obj):
    body = json.dumps(obj, default=str).encode()
    h.send_response(code)
    h.send_header("Content-Type", "application/json; charset=utf-8"); h.send_header("Content-Length", str(len(body)))
    h.send_header("Cache-Control", "no-store"); h.send_header("Referrer-Policy", "no-referrer")
    h.end_headers()
    if h.command != "HEAD": h.wfile.write(body)

def _body(h, limit=MAX_JSON, raw=False):
    try: n = int(h.headers.get("Content-Length") or "-1")
    except ValueError: n = -1
    if n < 0: raise HErr(411, "Content-Length required")
    if n > limit: raise HErr(413, "body too large")
    data = h.rfile.read(n)
    if raw: return data
    if (h.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
        raise HErr(415, "Content-Type must be application/json")
    try: b = json.loads(data.decode() or "{}")
    except (ValueError, UnicodeDecodeError): raise HErr(400, "invalid JSON")
    if not isinstance(b, dict): raise HErr(400, "JSON object expected")
    return b

def _ip(h):
    try: return h.client_ip()
    except Exception: return h.client_address[0]

def _base(h):
    host = h.headers.get("Host") or "localhost"
    proto = "https" if (h.headers.get("X-Forwarded-Proto") or "").startswith("https") else "http"
    return f"{proto}://{host}"

def _url(u, field, required=False):
    if u in (None, ""):
        if required: raise HErr(400, f"{field} is required")
        return None
    from ..netguard import validate_url, Blocked
    try: validate_url(u)
    except Blocked as e: raise HErr(400, f"{field}: {e}")
    return u.strip()

def _brand_in(b, cur=None, tid=None):
    out = dict(cur or {})
    if "display_name" in b or cur is None:
        v = (b.get("display_name") or "").strip()
        if not TEXT.match(v): raise HErr(400, "display_name: 1-120 letters, numbers and basic punctuation")
        out["display_name"] = v
    for k, n in (("location", 80), ("tagline", 120)):
        if k in b:
            v = (b.get(k) or "").strip()
            if v and (len(v) > n or not TEXT.match(v)): raise HErr(400, f"{k}: up to {n} plain characters")
            out[k] = v
    if "preset" in b:
        p = presets.BY_ID.get(b.get("preset"))
        if not p: raise HErr(400, "unknown theme preset")
        out["preset"] = p["id"]
        if "primary" not in b: out["primary"] = p["primary"]
        if "accent" not in b: out["accent"] = p["accent"]
    for k in ("primary", "accent"):
        if k in b:
            if not HEX.match(b[k] or ""): raise HErr(400, f"{k}: color like #1a2b3c")
            out[k] = b[k].lower()
    if "domains" in b:
        ds = b["domains"]
        if not isinstance(ds, list) or len(ds) > 5: raise HErr(400, "domains: up to 5 hostnames")
        clean = []
        for d in ds:
            d = (d or "").strip().lower().rstrip(".")
            if not HOST_RE.match(d) or d.endswith(".onrender.com"): raise HErr(400, f"domains: '{d[:60]}' is not a valid custom hostname")
            owner = store.tenant_for_host(d)
            if owner and owner != tid: raise HErr(409, f"{d} is already mapped to another store")
            clean.append(d)
        out["domains"] = clean
    return out

def public_brand(t):
    b = t.get("brand") or {}
    base = (os.environ.get("DEALERBOT_DOMAIN") or "").strip()
    return {"tid": t["id"], "display_name": b.get("display_name"), "location": b.get("location") or "", "tagline": b.get("tagline") or "",
            "primary": b.get("primary") or "#c7c9ce", "accent": b.get("accent") or "#4f8cff", "has_logo": bool(b.get("logo_type")),
            "logo_url": f"/api/wl/t/{t['id']}/logo" if b.get("logo_type") else None, "demo": bool(t.get("demo")),
            "preset": b.get("preset") or "neutral", "accent_hover": b.get("accent_hover"), "accent_text": b.get("accent_text"), "nav": b.get("nav"), "site_colors": b.get("site_colors"), "theme_note": presets.NOTE, "domains": b.get("domains") or [], "subdomain": (f"{b.get('subdomain')}.{base}" if base and b.get("subdomain") else None),
            "path": f"/s/{t['id']}/"}

# ---------------- handlers ----------------
ROLES = ["General Manager", "Owner / Dealer Principal", "General Sales Manager", "Used Car Manager", "Internet / BDC Manager", "Other manager"]
STEPS = ["signup", "brand", "inventory", "vinsolutions", "vauto", "dms", "authorize", "finish"]

def _rate(bucket, key, per_key, glob, window=3600):
    now = time.time()
    with _rl_lock:
        k0 = (bucket, key)
        for k in [k for k in _rl if k[0] == bucket]: _rl[k] = [x for x in _rl[k] if now - x < window]
        if len(_rl[k0]) >= per_key or sum(len(v) for k, v in _rl.items() if k[0] == bucket) >= glob:
            return False
        _rl[k0].append(now); return True

def signup(h):
    iph = hashlib.sha256(_ip(h).encode()).hexdigest()[:16]
    b = _body(h)
    allowed = {"dealership_name", "rooftop_address", "gm_name", "gm_email", "password", "role", "website_url", "inventory_feed_url", "preset"}
    if set(b) - allowed: raise HErr(400, "unknown fields: " + ", ".join(sorted(set(b) - allowed))[:200])
    errs = []
    name = (b.get("dealership_name") or "").strip(); addr = (b.get("rooftop_address") or "").strip()
    gm = (b.get("gm_name") or "").strip(); email = (b.get("gm_email") or "").strip().lower(); pw = b.get("password") or ""; role = b.get("role")
    if not TEXT.match(name): errs.append("Dealership name: 1-120 letters, numbers and basic punctuation")
    if not addr or len(addr) > 200 or not re.match(r"^[\w .,&'()/#-]+$", addr, re.U): errs.append("Rooftop address is required")
    if not TEXT.match(gm): errs.append("GM name is required")
    if not re.match(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-zA-Z]{2,24}$", email): errs.append("GM email looks wrong")
    if not isinstance(pw, str) or len(pw) < 10 or len(pw) > 200: errs.append("Password: at least 10 characters")
    if role not in ROLES: errs.append("Pick your role")
    if errs: raise HErr(400, "Please fix: " + "; ".join(errs), errs)
    web = _url(b.get("website_url"), "website_url"); feed = _url(b.get("inventory_feed_url"), "inventory_feed_url")
    if not _rate("signup", iph, SIGNUPS_PER_IP_HOUR, SIGNUPS_GLOBAL_HOUR):
        raise HErr(429, "Too many new stores from here right now. Try again later.")
    if os.path.exists(store.users_path()) and email in store._read_json(store.users_path(), {}):
        raise HErr(409, "That email already has a store. Sign in to resume.")
    tid = store.new_tid(name)
    pr = presets.BY_ID.get(b.get("preset") or "neutral") or presets.BY_ID["neutral"]
    brand = {"display_name": name, "location": addr, "tagline": "", "preset": pr["id"], "primary": pr["primary"], "accent": pr["accent"], "subdomain": tid, "domains": []}
    doc = {"id": tid, "created_at": store.now_iso(), "visibility": "public", "demo": False, "brand": brand, "rooftop_address": addr,
           "website_url": web, "inventory_feed_url": feed, "feed_status": "saved_not_read_yet" if (web or feed) else "not_provided",
           "contact": {"name": gm, "email": email, "role": role}, "auth": {"mode": "store_token"}, "created_by_ip_hash": iph,
           "onboarding": {"step": "brand", "done": ["signup"], "started_at": store.now_iso()}, "bot_mode": "off"}
    store.create(doc)
    try: store.add_user(tid, email, gm, role, pw)
    except FileExistsError:
        import shutil; shutil.rmtree(store.tdir(tid), ignore_errors=True); raise HErr(409, "That email already has a store. Sign in to resume.")
    tok = store.issue_token(tid, f"{gm} ({role})", ttl=store.SESSION_TTL)
    workers.log_action(tid, "Onboarding", "store_created", "done", f"{gm} ({role})")
    return 201, {"tid": tid, "store_token": tok, "page": f"/s/{tid}/", "brand": public_brand(store.tenant(tid)), "onboarding": store.tenant(tid)["onboarding"]}

def login(h):
    iph = hashlib.sha256(_ip(h).encode()).hexdigest()[:16]
    if not _rate("login", iph, 10, 300, 900): raise HErr(429, "Too many sign-in attempts. Wait 15 minutes.")
    b = _body(h)
    r = store.login(b.get("email"), b.get("password"))
    if not r: raise HErr(401, "Email or password is wrong.")
    t = store.tenant(r[0])
    return 200, {"tid": r[0], "store_token": r[1], "page": f"/s/{r[0]}/", "onboarding": t.get("onboarding")}

ADDONS = [{"id": "amazon_parts", "name": "Amazon parts ordering", "status": "coming", "status_text": "Add-on · connect later",
           "note": "Not built yet. No account is connected and nothing is ordered."},
          {"id": "social_posting", "name": "Social media posting", "status": "coming", "status_text": "Add-on · connect later",
           "note": "Not built yet. No account is connected and nothing is posted."}]

def me(ctx):
    t = store.tenant(ctx.tid)
    return {"tid": ctx.tid, "role": ctx.role, "actor": ctx.actor, "auth": ctx.auth, "brand": public_brand(t),
            "onboarding": t.get("onboarding") or {"step": "finish", "done": STEPS}, "steps": STEPS, "bot_mode": t.get("bot_mode") or "off",
            "website_url": t.get("website_url") if ctx.admin else None, "inventory_feed_url": t.get("inventory_feed_url") if ctx.admin else None,
            "connections": connections.overview(ctx.tid) if ctx.admin else None, "roles": ROLES, "automation": workers.settings(ctx.tid), "addons": ADDONS, "billing": billing.status(ctx.tid)}

def golive(ctx):
    a = connections.authorization(ctx.tid)
    if not a: raise HErr(409, "Sign the authorization first.")
    with store.lock(ctx.tid):
        t = store.tenant(ctx.tid)
        t["bot_mode"] = "draft_approval"; t["live_at"] = store.now_iso()
        ob = t.setdefault("onboarding", {}); ob["step"] = "done"; ob["done"] = STEPS; ob["finished_at"] = store.now_iso()
        store.write(ctx.tid, "tenant.json", t)
    workers.log_action(ctx.tid, "Onboarding", "bot_on_draft_approval_mode", "on", ctx.actor,
                       detail="Bot ON in Draft & Approval mode. Every action is a draft; nothing sends or executes without a manager's approval. Automation toggles OFF.")
    jobs = []
    for cat in ("pricing", "leads"):         # first dry-run jobs: drafts if data exists, otherwise an honest 'needs input'
        try:
            j = workers.enqueue(ctx.tid, cat, {}, ctx.actor + " (go-live)", trigger="go_live"); jobs.append(workers.run_job(ctx.tid, j["id"]))
        except workers.WErr: pass
    return {"bot_mode": "draft_approval", "jobs": jobs, "page": f"/s/{ctx.tid}/"}

def resolve_public(h, q):
    tid = (q.get("tid") or [None])[0] or store.tenant_for_host(h.headers.get("Host"))
    if not tid: raise HErr(404, "store not found")
    ctx = auth.resolve(h, tid, "brand")
    return 200, {"brand": public_brand(store.tenant(tid)), "role": ctx.role, "auth": ctx.auth, "actor": ctx.actor,
                 "powered_by": "Powered by Dealer Bot"}

def overview_counts(tid, t):
    ds = workers.drafts(tid); js = workers.jobs(tid, 500); acts = workers.actions(tid, 2000)
    now = store.now_iso(); demo = bool(t.get("demo"))
    tag = "DEMO DATA" if demo else "MEASURED"
    src = "this store's action log" + (" (fictional DEMO store)" if demo else "")
    c = lambda key, label, v, note=None: {"key": key, "label": label, "value": v, "tag": tag, "source": src, "as_of": now, "note": note}
    out = [c("pending", "Drafts awaiting approval", sum(1 for d in ds if d["status"] == "pending")),
           c("approved", "Drafts approved", sum(1 for d in ds if d["status"] == "approved")),
           c("rejected", "Drafts rejected", sum(1 for d in ds if d["status"] == "rejected")),
           c("edited", "Drafts edited by a manager", sum(1 for d in ds if d.get("edited"))),
           c("executed", "Actions executed in a live system", 0, "Safe mode: nothing executes. DEALERBOT_SENDING_ENABLED=0 and no live adapter exists."),
           c("jobs", "Bot jobs run (dry-run)", len(js)),
           c("needs_input", "Jobs waiting for typed input", sum(1 for j in js if j["status"] == "needs_input"))]
    u = usage.summary(tid)
    out += [{"key": "page_views", "label": "Page views logged", "value": u["page_views"], "tag": "MEASURED", "source": u["source"], "as_of": u["last_at"] or now, "note": u["note"]},
            {"key": "api_calls", "label": "API calls logged", "value": u["api_calls"], "tag": "MEASURED", "source": u["source"], "as_of": u["last_at"] or now, "note": u["note"]}]
    inv, meta = workers.SimulationAdapter().inventory(tid)
    if inv:
        out.append({"key": "units", "label": "Units listed on the website", "value": len(inv.get("units") or []), "tag": meta["label"],
                    "source": meta["source"], "as_of": meta["as_of"], "note": None})
    else:
        out.append({"key": "units", "label": "Units listed on the website", "value": None, "tag": "ACTUAL", "source": "no inventory read yet", "as_of": None,
                    "note": "Add a website / inventory feed URL. The feed is read only after it is verified."})
    imp = (t.get("inventory_import") or {})
    if imp:
        src = imp.get("source") or {}
        out.append({"key": "imported_units", "label": "Units in imported inventory (read-only copy)", "value": (imp.get("counts") or {}).get("imported"),
                    "tag": imp.get("label") or "ACTUAL", "source": ("feed " + src.get("url", "")) if src.get("kind") == "feed_url" else ("file " + src.get("name", "upload")),
                    "as_of": imp.get("imported_at"), "note": f"{(imp.get('counts') or {}).get('errors', 0)} row(s) not imported because of errors. Prices are never changed."})
    return out

def dashboard(ctx):
    t = store.tenant(ctx.tid)
    return {"store": public_brand(t), "role": ctx.role, "generated_at": store.now_iso(), "counts": overview_counts(ctx.tid, t),
            "pending": workers.drafts(ctx.tid, "pending")[:100], "actions": workers.actions(ctx.tid, 300),
            "settings": workers.settings(ctx.tid), "categories": workers.CATEGORIES,
            "connections": [{k: x[k] for k in ("id", "name", "status", "status_text")} for x in connections.overview(ctx.tid)["tools"]],
            "billing": billing.status(ctx.tid), "addons": ADDONS,
            "safety": {"sending_enabled": workers.sending_enabled(), "mode": "SAFE MODE: drafts only. Nothing is sent, changed or submitted.",
                       "live_automation": "Not built. Needs dealer credentials, written authorization and Ryder's approval."},
            "website": {"website_url": t.get("website_url") if ctx.admin or t.get("demo") else None,
                        "inventory_feed_url": t.get("inventory_feed_url") if ctx.admin else None, "feed_status": t.get("feed_status") or "not_read_yet"},
            "data_note": ("DEMO DATA: Example Motors is a fictional store. Every lead, unit and count here is simulated." if t.get("demo") else
                          "Labels: ACTUAL = read from a real source, MEASURED = counted by Dealer Bot, USER INPUT = typed by a manager, "
                          "ESTIMATED = computed from listed data. No number here claims that Dealer Bot caused a result.")}

def brand_scan(ctx, tid, t, b):
    """Auto-detect brand colors. Admin: the store's own website (URL saved). DEMO store: only the bundled fictional sample page or the
    demo's own configured website; nothing is saved."""
    preset = (t.get("brand") or {}).get("preset") or "neutral"
    if not ctx.admin:
        if not _rate("scan_demo", "all", 40, 120): raise HErr(429, "The demo color check is busy. Try again in a while.")
        if b.get("source") == "sample": r = brandscan.scan_sample(preset)
        elif b.get("url") and b.get("url") == t.get("website_url"): r = brandscan.scan(t["website_url"], preset)
        else: raise HErr(403, "The DEMO store can only read its bundled DEMO sample website. Create your store to read your own site.")
        r["saved"] = False; r["label"] = "DEMO"; return {"scan": r}
    if not _rate("scan", tid, 12, 300): raise HErr(429, "Too many color checks for this store this hour.")
    url = _url(b.get("url") or t.get("website_url"), "url", required=True)
    r = brandscan.scan(url, preset)
    r["saved"] = True; r["label"] = "ACTUAL" if r["ok"] else "PRESET"; r["requested_url"] = url
    with store.lock(tid):
        store.write(tid, "brand_scan.json", r)
        t = store.tenant(tid); t["website_url"] = url; store.write(tid, "tenant.json", t)
    workers.log_action(tid, "Branding", "brand_colors_auto_detected" if r["ok"] else "brand_colors_fallback_to_preset", "done", ctx.actor)
    return {"scan": r}

COLOR_ROLES = (("accent", "Accent (buttons, links)"), ("accent_hover", "Accent hover"), ("accent_text", "Text on accent"), ("nav", "Header / nav"))
def brand_colors(ctx, tid, b):
    vals = {}
    for k, _ in COLOR_ROLES:
        if not HEX.match(b.get(k) or ""): raise HErr(400, f"{k}: color like #1a2b3c")
        vals[k] = b[k].lower()
    scan = store.read(tid, "brand_scan.json") or {}
    pal = scan.get("palette") or {}
    colors = []
    for k, label in COLOR_ROLES:
        p = pal.get(k) or {}
        if p.get("hex") == vals[k]: basis, src = p.get("basis") or "auto-detected", p.get("source") or ""
        else: basis, src = "USER INPUT", "chosen by a manager" + (f" (auto-detect proposed {p['hex']})" if p.get("hex") else "")
        colors.append({"hex": vals[k], "role": label, "key": k, "basis": basis, "source": f"{basis}: {src}" if src else basis})
    auto = bool(scan) and any(c["basis"] == "auto-detected" for c in colors)
    sc = {"page": scan.get("page") or "no website read", "fetched_at": scan.get("fetched_at"), "active": True, "auto_detected": auto,
          "fallback": bool(scan.get("fallback")), "accepted_at": store.now_iso(), "accepted_by": ctx.actor, "accepted": vals,
          "edited": any(c["basis"] == "USER INPUT" for c in colors), "colors": colors,
          "note": ("Auto-detected from the store's own website, then reviewed and accepted by a manager." if auto else "Chosen by a manager.")
                  + " Not official manufacturer colors."}
    with store.lock(tid):
        t = store.tenant(tid); br = t.setdefault("brand", {})
        br.update(accent=vals["accent"], accent_hover=vals["accent_hover"], accent_text=vals["accent_text"], nav=vals["nav"], site_colors=sc)
        store.write(tid, "tenant.json", t)
    workers.log_action(tid, "Branding", "brand_colors_accepted", "done", ctx.actor, auto_detected=auto, edited=sc["edited"])
    return {"brand": public_brand(store.tenant(tid))}

def inventory_post(h, ctx, tid, t, rest):
    if rest == "inventory/import" and not ctx.admin: raise HErr(403, "The DEMO store never saves an import. Create your store to import your inventory.")
    if not _rate("inv_demo" if not ctx.admin else "inv", "all" if not ctx.admin else tid, 60 if ctx.admin else 120, 600):
        raise HErr(429, "Too many inventory previews right now. Try again shortly.")
    b = _body(h, MAX_FEED_JSON)
    try:
        parsed, source = inventory.read_source(b, allow_url=ctx.admin)
        mapping = inventory.clean_mapping(b.get("mapping"), parsed["columns"])
        if rest == "inventory/preview":
            label = "ACTUAL" if ctx.admin else "DEMO"
            out, _, _ = inventory.preview(parsed, mapping, label)
            out["source"] = source; out["saved"] = False
            if not ctx.admin: out["demo_note"] = "DEMO store: preview only, nothing is saved. Units in the DEMO sample file are fictional."
            return 200, out
        if mapping is None: raise HErr(400, "Confirm the column mapping first.")
        s = inventory.save(tid, parsed, mapping, source, ctx.actor)
    except inventory.IErr as e: raise HErr(e.code, e.msg)
    workers.log_action(tid, "Inventory", "inventory_imported_read_only", "done", ctx.actor, rows=s["counts"]["imported"], errors=s["counts"]["errors"])
    return 200, {"import": s, "saved": True}

def handle_tenant(h, method, tid, rest, q):
    need = "write" if method == "POST" else "read"
    if rest in ("brand", "logo") and method == "GET":
        need = "brand"
    ctx = auth.resolve(h, tid, need)
    if need != "brand" and ctx.role not in ("admin", "demo"):
        raise HErr(403, "sign in with this store's token")
    t = store.tenant(tid)
    def admin_only():
        if not ctx.admin: raise HErr(403, "The public DEMO store is read-only for this action.")
    if method == "GET":
        if rest == "brand": return 200, {"brand": public_brand(t), "role": ctx.role}
        if rest == "logo":
            b = t.get("brand") or {}
            try:
                with open(store.tpath(tid, "logo.bin"), "rb") as f: data = f.read()
            except (OSError, KeyError): raise HErr(404, "no logo uploaded")
            return 200, ("raw", b.get("logo_type") or "application/octet-stream", data)
        if rest == "dashboard": return 200, dashboard(ctx)
        if rest == "me": return 200, me(ctx)
        if rest == "connections":
            ov = connections.overview(tid)
            if not ctx.admin:
                for x in ov["tools"]: x["authorization"] = None
            return 200, ov
        if rest == "approvals": return 200, {"drafts": workers.drafts(tid, (q.get("status") or [None])[0]), "role": ctx.role}
        if rest == "jobs": return 200, {"jobs": workers.jobs(tid), "categories": workers.CATEGORIES}
        if rest == "actions": return 200, {"actions": workers.actions(tid)}
        if rest == "usage":
            admin_only(); return 200, usage.summary(tid)
        if rest == "billing": return 200, billing.status(tid)
        if rest == "automation": return 200, workers.settings(tid)
        if rest == "inventory":
            if not ctx.admin:
                return 200, {"import": None, "label": "DEMO", "demo": True, "read_only_note": inventory.READ_ONLY_NOTE,
                             "note": "The fictional DEMO store never saves an import. Try the DEMO sample file to see the preview."}
            return 200, {"import": inventory.summary(tid, 200), "label": "ACTUAL", "demo": False, "read_only_note": inventory.READ_ONLY_NOTE}
        if rest == "brand/scan":
            admin_only(); return 200, {"scan": store.read(tid, "brand_scan.json"), "website_url": t.get("website_url")}
        raise HErr(404, "not found")
    # ---- POST
    if rest == "logo":
        admin_only()
        ct = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ct not in LOGO_MAGIC: raise HErr(415, "Logo must be PNG, JPEG or WebP (no SVG).")
        data = _body(h, MAX_LOGO, raw=True)
        if not data.startswith(LOGO_MAGIC[ct]) or (ct == "image/webp" and data[8:12] != b"WEBP"): raise HErr(400, "file content does not match its type")
        with store.lock(tid):
            p = store.tpath(tid, "logo.bin")
            with open(p, "wb") as f: f.write(data)
            t = store.tenant(tid); t.setdefault("brand", {})["logo_type"] = ct; store.write(tid, "tenant.json", t)
        workers.log_action(tid, "Branding", "logo_uploaded", "done", ctx.actor)
        return 200, {"brand": public_brand(store.tenant(tid))}
    if rest in ("inventory/preview", "inventory/import"):
        return inventory_post(h, ctx, tid, t, rest)
    b = _body(h)
    if rest == "brand/scan":
        return 200, brand_scan(ctx, tid, t, b)
    if rest == "brand/colors":
        admin_only(); return 200, brand_colors(ctx, tid, b)
    if rest == "brand":
        admin_only()
        with store.lock(tid):
            t = store.tenant(tid); nb = _brand_in(b, t.get("brand") or {}, tid)
            sc = nb.get("site_colors")
            if sc and sc.get("active") and sc.get("accepted", {}).get("accent") != nb.get("accent"):
                sc["active"] = False; sc["superseded_at"] = store.now_iso()     # a preset / manual accent replaced the auto colors
                for k in ("accent_hover", "accent_text"): nb.pop(k, None)
            t["brand"] = nb; store.write(tid, "tenant.json", t)
        store.invalidate_hosts(); workers.log_action(tid, "Branding", "brand_updated", "done", ctx.actor)
        return 200, {"brand": public_brand(store.tenant(tid))}
    if rest == "feed":
        admin_only()
        web = _url(b.get("website_url"), "website_url"); feed = _url(b.get("inventory_feed_url"), "inventory_feed_url")
        with store.lock(tid):
            t = store.tenant(tid)
            if web: t["website_url"] = web
            t["inventory_feed_url"] = feed; t["feed_status"] = "saved_not_read_yet" if (feed or web) else t.get("feed_status")
            store.write(tid, "tenant.json", t)
        workers.log_action(tid, "Onboarding", "feed_saved", "done", ctx.actor)
        return 200, {"website_url": t.get("website_url"), "inventory_feed_url": feed, "feed_status": t["feed_status"]}
    m = re.fullmatch(r"connections/([a-z]+)/twofa(/test|/remove_key)?", rest)
    if m:
        admin_only()
        cid = m.group(1)
        if cid not in connections.TOOLS: raise HErr(404, "unknown tool")
        try:
            if m.group(2) == "/test":
                r = twofa.test_code(tid, cid)            # the 6-digit code + seconds left only; never the key; not logged
                workers.log_action(tid, "Connections", "twofa_test_code_shown", "done", ctx.actor, tool=cid)
                return 200, {"test": r}
            if m.group(2) == "/remove_key":
                twofa.remove_key(tid, cid); workers.log_action(tid, "Connections", "twofa_key_removed", "done", ctx.actor, tool=cid)
            else:
                st = twofa.save(tid, cid, b, ctx.actor)
                workers.log_action(tid, "Connections", "twofa_option_saved", st["method"], ctx.actor, tool=cid, key_saved=st["key_saved"])
        except twofa.TErr as e: raise HErr(e.code, e.msg)
        return 200, connections.overview(tid)
    m = re.fullmatch(r"connections/([a-z]+)(/remove|/test)?", rest)
    if m:
        admin_only()
        try:
            if m.group(2) == "/remove": connections.remove(tid, m.group(1)); workers.log_action(tid, "Connections", "credentials_removed", "done", ctx.actor, tool=m.group(1))
            elif m.group(2) == "/test":
                r = connections.test(tid, m.group(1), ctx.actor)
                workers.log_action(tid, "Connections", "connection_test_dry_run", r["status"], ctx.actor, tool=m.group(1))
                ov = connections.overview(tid); ov["test"] = r; return 200, ov
            else:
                connections.save(tid, m.group(1), b, ctx.actor)
                workers.log_action(tid, "Connections", "credentials_saved", "awaiting_verification", ctx.actor, tool=m.group(1))
        except connections.CErr as e: raise HErr(e.code, e.msg)
        return 200, connections.overview(tid)
    if rest == "authorize":
        admin_only()
        try: a = connections.sign(tid, b, ctx.actor, hashlib.sha256(_ip(h).encode()).hexdigest()[:10])
        except connections.CErr as e: raise HErr(e.code, e.msg)
        workers.log_action(tid, "Onboarding", "authorization_signed", "signed", ctx.actor, signer=a["signer_name"], title=a["signer_title"])
        return 200, {"authorization": a}
    if rest == "onboarding":
        admin_only()
        step = b.get("step")
        if step not in STEPS: raise HErr(400, "unknown step")
        with store.lock(tid):
            t = store.tenant(tid); ob = t.setdefault("onboarding", {"done": []})
            if ob.get("step") != "done":
                ob["step"] = step
                for d in b.get("done") or []:
                    if d in STEPS and d not in ob.setdefault("done", []): ob["done"].append(d)
                ob["saved_at"] = store.now_iso(); store.write(tid, "tenant.json", t)
        return 200, {"onboarding": store.tenant(tid)["onboarding"]}
    if rest == "golive":
        admin_only(); return 200, golive(ctx)
    if rest == "automation":
        admin_only(); return 200, workers.set_automation(tid, b.get("automation") or {}, ctx.actor)
    if rest == "jobs":
        if ctx.role == "demo" and len(workers.jobs(tid, 1000)) > 400: raise HErr(429, "demo store job limit reached")
        job = workers.enqueue(tid, b.get("category"), b.get("input") or {}, ctx.actor)
        job = workers.run_job(tid, job["id"])           # dry-run is fast; run inline so the inbox updates immediately
        return 202, {"job": job}
    m = re.fullmatch(r"approvals/(dr_[a-f0-9]{16})/(approve|reject|edit)", rest)
    if m:
        d = workers.decide(tid, m.group(1), m.group(2), b.get("approver") or (ctx.actor if m.group(2) == "edit" else ""), ctx.actor, b.get("edits"))
        return 200, {"draft": d}
    if rest == "billing/checkout":
        admin_only()
        try: return 200, billing.checkout(tid, _base(h))
        except billing.BErr as e: raise HErr(e.code, e.msg)
    if rest == "billing/portal":
        admin_only()
        try: return 200, billing.portal(tid, _base(h))
        except billing.BErr as e: raise HErr(e.code, e.msg)
    raise HErr(404, "not found")

def handle(h, method, path, q):
    """Returns True when the request was handled."""
    if not path.startswith("/api/wl/"):
        return False
    try:
        if path == "/api/wl/resolve" and method == "GET": code, obj = resolve_public(h, q)
        elif path == "/api/wl/signup" and method == "POST": code, obj = signup(h)
        elif path == "/api/wl/login" and method == "POST": code, obj = login(h)
        elif path == "/api/wl/logout" and method == "POST": store.revoke_token(auth._token(h)); code, obj = 200, {"ok": True}
        elif path == "/api/wl/presets" and method == "GET": code, obj = 200, presets.listing()
        elif path == "/api/wl/roles" and method == "GET": code, obj = 200, {"roles": ROLES, "steps": STEPS}
        elif path == "/api/wl/plan" and method == "GET": code, obj = 200, {"plan": billing.plan(), "configured": billing.configured(),
                                                                            "message": None if billing.configured() else "Billing not configured – test mode"}
        elif path == "/api/wl/connect-catalog" and method == "GET":
            code, obj = 200, {"tools": connections.catalog(), "authorization_text": connections.AUTH_TEXT_V1, "partner_claim": connections.NOT_PARTNER}
        elif path == "/api/wl/billing/webhook" and method == "POST":
            raw = _body(h, 256 * 1024, raw=True)
            try: code, obj = 200, billing.webhook(raw, h.headers.get("Stripe-Signature") or "")
            except billing.BErr as e: raise HErr(e.code, e.msg)
        else:
            m = re.fullmatch(r"/api/wl/t/([a-z0-9][a-z0-9-]{2,47})/([a-z_/0-9]+)", path)
            if not m or method not in ("GET", "POST"): raise HErr(404, "not found")
            code, obj = handle_tenant(h, method, m.group(1), m.group(2), q)
        if isinstance(obj, tuple) and obj[0] == "raw":
            h.send_response(code); h.send_header("Content-Type", obj[1]); h.send_header("Content-Length", str(len(obj[2])))
            h.send_header("Cache-Control", "no-cache"); h.send_header("Content-Security-Policy", "default-src 'none'"); h.end_headers()
            if h.command != "HEAD": h.wfile.write(obj[2])
        else:
            _send(h, code, obj)
    except (HErr, auth.AErr, workers.WErr) as e:
        _send(h, e.code, {"error": e.msg, **({"details": e.details} if getattr(e, "details", None) else {})})
    except Exception:
        traceback.print_exc(); _send(h, 500, {"error": "internal error"})
    return True

def boot(seed_dir):
    """Called once at server start: seed bundled tenants (missing only), start workers, give the DEMO store a first job."""
    added = store.seed(seed_dir)
    for tid in store.list_tids():
        t = store.tenant(tid)
        if t.get("demo") and not workers.jobs(tid, 1):
            for cat in ("leads", "pricing"):
                try:
                    j = workers.enqueue(tid, cat, {}, "demo seed (fictional)", trigger="demo_seed"); workers.run_job(tid, j["id"])
                except Exception: traceback.print_exc()
    workers.start()
    return added
