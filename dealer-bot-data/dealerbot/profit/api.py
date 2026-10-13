"""HTTP for the Profit Engine: /api/engine/<tenant>/... plus POST /api/v1/demo-requests (store only, sends nothing).
Reuses the pricing API's auth model (platform session for account tenants; per-browser sandbox for seeded/demo tenants).
Nothing here sends anything to anyone."""
import os, re, json, time, secrets, datetime, threading
from ..pricing import api as PA
from ..pricing.store import read_json, atomic_write, append_jsonl, now_iso, lock, DATA_ROOT
from . import engine as EN, make_demo, roles as R, gm as GM

PErr = PA.PErr
DEMO_REQ = os.path.join(os.environ.get("DEALERBOT_DATA_DIR") or DATA_ROOT, "data", "demo_requests.jsonl")
MANUAL_MIN_GAP_S = 30 * 60          # polite: one manual rival check per store per 30 min
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,20}$")

def _ctx(h, method, tid):
    if tid == make_demo.DEMO_ID:
        make_demo.ensure()
    pc = PA._auth(h, method, tid)
    role = (h.headers.get("X-DB-Role") or "").strip().lower()
    if pc.mode == "account":
        role = R.norm(pc.role)            # server-side role from the session, never from a header
    else:
        role = R.norm(role or "gm")
    ctx = EN.Ctx(tid, pc.cfg, pc.scope, pc.actor if pc.mode == "account" else f"{R.label(role)} (" + ("private review view" if pc.cfg.get("review") else "demo sandbox") + ")", role, pc.mode)
    return ctx, pc

def handle(h, method, path, q):
    if path == "/api/v1/demo-requests":
        return _demo_request(h, method)
    if not path.startswith("/api/engine/"):
        return False
    extra = []
    try:
        parts = [p for p in path.split("/") if p][2:]
        if method not in ("GET", "POST", "HEAD"):
            raise PErr(405, "method not allowed")
        if not parts:
            raise PErr(404, "not found")
        ip = h.client_ip() if hasattr(h, "client_ip") else "?"
        PA._rl("en:" + ip, 300, 60)
        if method == "HEAD": method = "GET"
        ctx, pc = _ctx(h, method, parts[0])
        if pc.cookie: extra.append(("Set-Cookie", pc.cookie))
        out = route(h, method, ctx, parts[1:], q)
        code, obj = out if isinstance(out, tuple) else (200, out)
        PA._send(h, code, obj, extra)
    except PErr as e:
        b = {"error": e.msg}
        if e.details: b["details"] = e.details
        PA._send(h, e.code, b, extra)
    except GM.GErr as e:
        b = {"error": e.msg}
        if e.details: b["details"] = e.details
        PA._send(h, e.code, b, extra)
    except PermissionError as e:
        PA._send(h, 403, {"error": str(e)}, extra)
    except (ValueError, KeyError) as e:
        PA._send(h, 409 if isinstance(e, ValueError) else 404, {"error": str(e).strip("'\"")}, extra)
    except Exception:
        import traceback
        print(now_iso(), "engine api error", traceback.format_exc()[-1500:], flush=True)
        PA._send(h, 500, {"error": "internal error"}, extra)
    return True

def route(h, method, ctx, p, q):
    g = method == "GET"
    n = len(p)
    if n == 1 and p[0] == "overview" and g:
        return EN.overview(ctx)
    if n == 1 and p[0] == "inventory" and g:
        if not R.can_view(ctx.role, "inventory"): raise PermissionError(f"Your role ({R.label(ctx.role)}) cannot view inventory")
        return EN.inventory_view(ctx, q)
    if n == 1 and p[0] == "agents" and g:
        return {"agents": EN.overview(ctx)["agents"]}
    if n == 1 and p[0] == "history" and g:
        ev = EN._hist(ctx)[-300:]
        return {"events": [e for e in reversed(ev) if R.can_view(ctx.role, e.get("dept"))][:200], "learning": list(EN._learning(ctx).values())}
    if n == 3 and p[0] == "decide" and not g:
        PA._rl("dec:" + ctx.scope.name, 120, 60)
        body = PA._body(h)
        return EN.decide(ctx, p[1], p[2], body)
    if n == 1 and p[0] == "assumptions":
        if g: return {"assumptions": EN.assumptions(ctx)}
        if ctx.role not in ("gm", "gsm"): raise PermissionError("Only the GM or GSM can change assumptions")
        res, errs = EN.set_assumptions(ctx, PA._body(h).get("assumptions") or {})
        if errs: raise PErr(400, "validation failed", errs)
        return {"assumptions": res}
    if n == 1 and p[0] == "targets":
        if g: return GM.pace(ctx)
        return GM.set_targets(ctx, PA._body(h))
    if n == 1 and p[0] == "pace" and g:
        return GM.pace(ctx)
    if n == 1 and p[0] == "golive":
        if g: return GM.golive(ctx)
        return GM.golive_set(ctx, PA._body(h))
    if n == 2 and p[0] == "onboarding" and p[1] == "status" and g:
        return GM.onboarding_status(ctx)
    if n == 2 and p[0] == "onboarding" and p[1] in ("inventory", "leads") and not g:
        PA._rl("up:" + ctx.scope.name, 20, 3600)
        if ctx.role not in ("gm", "gsm"): raise PermissionError("Only the GM or GSM can upload data")
        b = GM.big_body(h)
        return (GM.import_inventory if p[1] == "inventory" else GM.import_leads)(ctx, str(b.get("csv") or ""))
    if n == 1 and p[0] == "refresh-hours" and not g:
        if ctx.role not in ("gm", "gsm"): raise PermissionError("Only the GM or GSM can change the refresh cadence")
        hrs = PA._body(h).get("hours")
        try: hrs = int(hrs)
        except (TypeError, ValueError): raise PErr(400, "hours: whole number 3-24")
        if hrs < 3 or hrs > 24: raise PErr(400, "hours: between 3 and 24 (polite crawling minimum)")
        atomic_write(ctx.scope.p("refresh.json"), {"hours": hrs, "by": ctx.actor, "at": now_iso()})
        eff = _effective(ctx)
        return {"hours": hrs, "effective_hours": eff["hours"], "note": eff["note"]}
    if n == 1 and p[0] == "refresh-hours" and g:
        return _effective(ctx)
    if n == 1 and p[0] == "check-rivals" and not g:
        if not R.can_act(ctx.role, "pricing"): raise PermissionError(f"Your role ({R.label(ctx.role)}) cannot start a rival check")
        return _check_rivals(ctx)
    raise PErr(404, "not found")

def _effective(ctx):
    s = read_json(ctx.scope.p("refresh.json"), {}) or {}
    want = s.get("hours") or EN.cfg_refresh_hours(ctx.cfg)
    if ctx.mode == "account":
        return {"hours": want, "configurable": True, "note": f"Your store's competitor prices are re-read about every {want} hours."}
    if ctx.cfg.get("demo"):
        return {"hours": want, "configurable": True, "simulated": True, "note": f"Demo store: simulated prices are regenerated daily. In a real account this sets how often rival prices are re-read (now {want} h)."}
    return {"hours": 6, "requested": want, "configurable": False, "note": "This shared public store is re-read by one shared loop about every 6 hours. Your own account can set 3-24 hours."}

def _check_rivals(ctx):
    d = os.path.join(PA.A.TENANTS_DIR, ctx.tid)
    fp = os.path.join(d, "manual_check.json")
    last = read_json(fp, {}) or {}
    now = time.time()
    if ctx.cfg.get("demo") and now - (last.get("ts") or 0) < MANUAL_MIN_GAP_S:
        return {"started": False, "simulated": True, "note": f"Demo store: simulated prices were refreshed {int((now - last['ts'])//60)} min ago. No real website was contacted."}
    if ctx.mode == "account" and not ctx.cfg.get("demo"):
        from ..dbx import rivals as RV
        cfg_now = read_json(os.path.join(PA.A.TENANTS_DIR, ctx.tid, "config.json"), {}) or {}
        if not cfg_now.get("competitors"):
            raise PErr(409, "No rival sites yet. Add a rival dealer's website in Connect → Website & inventory first.")
        run = RV.job_running(cfg_now)
        if run:
            return {"started": False, "already_running": True, "job_id": run["job_id"], "status_url": f"/api/jobs/{run['job_id']}", "note": "A read is already in progress for this store."}
        if RV.never_read(ctx.tid):
            last = {}      # a newly added rival has never been read: allow one check now (still one request stream, robots.txt honored)
    if now - (last.get("ts") or 0) < MANUAL_MIN_GAP_S:
        wait = int(MANUAL_MIN_GAP_S - (now - last["ts"]))
        raise PErr(429, f"A rival check ran {int((now - last['ts'])//60)} min ago. To stay polite to the rival sites, checks are limited to one per 30 minutes (available again in {wait//60 + 1} min).")
    if ctx.cfg.get("demo"):
        make_demo.ensure(True)
        atomic_write(fp, {"ts": now, "at": now_iso(), "by": ctx.actor, "simulated": True, "job": None})
        return {"started": False, "simulated": True, "note": "Demo store: simulated prices were regenerated. No real website was contacted."}
    from .. import jobsvc
    if os.environ.get("DEALERBOT_SYNC_DISABLED") == "1":
        raise PErr(503, "Syncing is disabled on this server")
    try:
        jid = jobsvc.enqueue(ctx.tid)
    except RuntimeError as e:
        raise PErr(503, str(e))
    atomic_write(fp, {"ts": now, "at": now_iso(), "by": ctx.actor, "job": jid})
    return {"started": True, "job_id": jid, "status_url": f"/api/jobs/{jid}", "note": "Rival check queued. It reads each public site politely (robots.txt, crawl delay) and takes a few minutes."}

_dr_rate = {}
def _demo_request(h, method):
    if method != "POST":
        PA._send(h, 405, {"error": "POST only"}); return True
    try:
        ip = h.client_ip() if hasattr(h, "client_ip") else "?"
        now = time.time()
        hist = [t for t in _dr_rate.get(ip, []) if t > now - 3600]
        if len(hist) >= 5: raise PErr(429, "Too many requests from this address. Try again later.")
        b = PA._body(h)
        name = re.sub(r"[\r\n<>]", "", str(b.get("name") or "")).strip()[:120]
        deal = re.sub(r"[\r\n<>]", "", str(b.get("dealership") or "")).strip()[:160]
        email = str(b.get("email") or "").strip()[:254]
        errs = []
        if not name: errs.append("name required")
        if not deal: errs.append("dealership required")
        if not EMAIL_RE.match(email): errs.append("a valid email is required")
        if errs: raise PErr(400, "validation failed", errs)
        rec = {"id": "dr_" + secrets.token_hex(6), "at": now_iso(), "name": name, "dealership": deal, "email": email,
               "phone": re.sub(r"[^\d+() .-]", "", str(b.get("phone") or ""))[:30], "message": str(b.get("message") or b.get("notes") or "").replace("\x00", "")[:1000],
               "source": str(b.get("source") or "marketing-site")[:40], "ip_hash": __import__("hashlib").sha256(ip.encode()).hexdigest()[:12], "emailed": False}
        hist.append(now); _dr_rate[ip] = hist
        append_jsonl(DEMO_REQ, rec)
        PA._send(h, 201, {"ok": True, "id": rec["id"], "stored": True, "emailed": False, "note": "Saved. Nothing was emailed or sent; Ryder will follow up personally."})
    except PErr as e:
        b = {"error": e.msg}
        if e.details: b["details"] = e.details
        PA._send(h, e.code, b)
    return True
