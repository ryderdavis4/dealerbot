"""HTTP handlers for /api/pricing/<tenant>/... Additive module: the host server calls handle(h, method, path, q) and, if it returns
True, the request has been answered. Nothing here sends anything to anyone.

Auth:
  * platform (private) tenants: the platform session cookie + CSRF header (uses dealerbot.api2 if installed). Managers approve/edit settings.
  * public seeded demo tenants: a per-browser sandbox (cookie dbps). Writes are stored in that sandbox only, so one visitor's costs and
    actions never affect anyone else's numbers. Same-origin + JSON content type required for writes.
"""
import os, re, json, gzip, time, secrets, urllib.parse, datetime, csv, io, threading, collections
from . import analysis as A, settings as S, actions as ACT, events as EV, briefing as BR, leads_src
from .store import Scope, read_json, atomic_write, now_iso, SID_RE, STATE_ROOT, lock

COOKIE = "dbps"
MAX_BODY = 64 * 1024
VIN_RE = re.compile(r"^[A-Za-z0-9]{5,20}$")
_rate = collections.defaultdict(collections.deque)
_rate_lock = threading.Lock()

class PErr(Exception):
    def __init__(self, code, msg, details=None):
        self.code, self.msg, self.details = code, msg, details

def _rl(key, limit, window):
    now = time.time()
    with _rate_lock:
        d = _rate[key]
        while d and d[0] < now - window:
            d.popleft()
        if len(d) >= limit:
            raise PErr(429, "Too many requests; slow down")
        d.append(now)
        if len(_rate) > 5000:
            for k in list(_rate)[:1000]:
                _rate.pop(k, None)

def _cookies(h):
    out = {}
    for part in (h.headers.get("Cookie") or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out

def _same_origin(h):
    src = h.headers.get("Origin") or h.headers.get("Referer")
    host = (h.headers.get("Host") or "").lower()
    if not src:
        return False
    try:
        return urllib.parse.urlsplit(src).netloc.lower() == host
    except ValueError:
        return False

def _body(h):
    ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if ctype != "application/json":
        raise PErr(415, "Content-Type must be application/json")
    try:
        n = int(h.headers.get("Content-Length") or "-1")
    except ValueError:
        n = -1
    if n < 0:
        raise PErr(411, "Content-Length required")
    if n > MAX_BODY:
        raise PErr(413, "body too large")
    try:
        j = json.loads(h.rfile.read(n).decode("utf-8")) if n else {}
    except (ValueError, UnicodeDecodeError):
        raise PErr(400, "invalid JSON")
    if not isinstance(j, dict):
        raise PErr(400, "JSON object expected")
    return j

def _send(h, code, obj, extra=None):
    raw = json.dumps(obj, default=str).encode()
    gz = "gzip" in (h.headers.get("Accept-Encoding") or "") and len(raw) > 4096
    if gz:
        raw = gzip.compress(raw, 5)
    h.send_response(code)
    h.send_header("Content-Type", "application/json; charset=utf-8")
    h.send_header("Content-Length", str(len(raw)))
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    if gz:
        h.send_header("Content-Encoding", "gzip")
    h.send_header("Vary", "Accept-Encoding")
    for k, v in (extra or []):
        h.send_header(k, v)
    h.end_headers()
    if h.command != "HEAD":
        h.wfile.write(raw)

def _https(h):
    return (h.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower() == "https" or bool(h.headers.get("CF-Visitor") and "https" in h.headers.get("CF-Visitor"))

class Ctx:
    def __init__(self, tid, cfg, scope, actor, role, mode, cookie=None):
        self.tid, self.cfg, self.scope, self.actor, self.role, self.mode, self.cookie = tid, cfg, scope, actor, role, mode, cookie

def _review_ok(h, cfg):
    """Private review view of an internal real-store reference tenant: allowed only with the tenant's own review key
    (header X-DB-Review, compared against the SHA-256 stored in its config). The key is never stored in clear text."""
    want = cfg.get("review_key_sha256")
    got = (h.headers.get("X-DB-Review") or "").strip() if h is not None else ""
    if not want or not got or len(got) > 200:
        return False
    import hashlib, hmac
    return hmac.compare_digest(hashlib.sha256(got.encode()).hexdigest(), want)

def _cfg(tid, h=None):
    if tid == "example-motors":     # simulated demo dealership (same file format as a synced store)
        try:
            from dealerbot.profit import make_demo
            make_demo.ensure()
        except Exception:
            pass
    if not re.match(r"^[a-z0-9][a-z0-9_-]{2,63}$", tid or ""):
        raise PErr(404, "tenant not found")
    cfg = read_json(os.path.join(A.TENANTS_DIR, tid, "config.json"))
    if not cfg or (cfg.get("hidden_from_public_listing") and not cfg.get("private") and not _review_ok(h, cfg)):
        raise PErr(404, "tenant not found")      # real-store reference tenants are internal only (not exposed in the public demo); a review key opens the private review view
    if cfg.get("hidden_from_public_listing") and not cfg.get("private"):
        cfg = dict(cfg); cfg["review"] = True; cfg.pop("review_key_sha256", None)
    return cfg

def _auth(h, method, tid):
    cfg = _cfg(tid, h)
    if cfg.get("private"):
        try:
            from dealerbot import api2, service
        except Exception:
            raise PErr(404, "tenant not found")
        try:
            s = api2.require(h, method)
        except service.ApiError as e:
            raise PErr(e.code, e.msg)
        if s["tenant_id"] != tid:
            raise PErr(404, "tenant not found")
        return Ctx(tid, cfg, Scope(tid).ensure(), s.get("name") or s.get("email") or s["user_id"], s["role"], "account")
    # public demo tenant: sandbox
    sid = _cookies(h).get(COOKIE)
    cookie = None
    if not sid or not SID_RE.match(sid):
        sid = secrets.token_hex(12)
        cookie = f"{COOKIE}={sid}; Path=/; HttpOnly; SameSite=Lax; Max-Age={180*86400}" + ("; Secure" if _https(h) else "")
    if method != "GET" and not _same_origin(h):
        raise PErr(403, "Cross-site request blocked")
    role = "manager" if (h.headers.get("X-DB-Role") or "manager") == "manager" else "salesperson"
    try:
        sc = Scope(tid, sid, public=True).ensure() if method != "GET" or os.path.isdir(Scope(tid, sid, public=True).dir) else Scope(tid, sid, public=True)
    except PermissionError as e:
        raise PErr(503, str(e))
    return Ctx(tid, cfg, sc, "sandbox visitor", role, "sandbox", cookie)

def _settings(ctx):
    return read_json(ctx.scope.p("settings.json"), {}) or {}

def _costs(ctx):
    return read_json(ctx.scope.p("costs.json"), {}) or {}

def _analyze(ctx):
    a = A.analyze(ctx.tid, _settings(ctx), _costs(ctx))
    if a is None:
        raise PErr(404, "tenant not found")
    return a

def _need_mgr(ctx):
    if ctx.role != "manager":
        raise PErr(403, "Managers only")

def _manual_leads(ctx):
    return read_json(ctx.scope.p("leads.json"), []) or []

def _all_leads(ctx):
    L = list(_manual_leads(ctx))
    if ctx.mode == "account":
        L += leads_src.leads_for(ctx.tid)
    return L

def _money_field(v, name, lo=0, hi=2_000_000, allow_none=True):
    if v in (None, ""):
        if allow_none:
            return None
        raise PErr(400, f"{name} required")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise PErr(400, f"{name}: number expected")
    if x != x or x < lo or x > hi:
        raise PErr(400, f"{name}: must be between {lo} and {hi}")
    return round(x, 2)

def handle(h, method, path, q):
    """Returns True if the path belongs to the pricing API."""
    if not path.startswith("/api/pricing/"):
        return False
    extra = []
    try:
        parts = [p for p in path.split("/") if p][2:]
        if method not in ("GET", "POST", "HEAD"):
            raise PErr(405, "method not allowed")
        if not parts:
            raise PErr(404, "not found")
        ip = h.client_ip() if hasattr(h, "client_ip") else "?"
        _rl("pr:" + ip, 400, 60)
        if method == "HEAD":
            method = "GET"
        tid = parts[0]
        ctx = _auth(h, method, tid)
        if ctx.cookie:
            extra.append(("Set-Cookie", ctx.cookie))
        out = route(h, method, ctx, parts[1:], q)
        code, obj = out if isinstance(out, tuple) else (200, out)
        _send(h, code, obj, extra)
    except PErr as e:
        b = {"error": e.msg}
        if e.details:
            b["details"] = e.details
        _send(h, e.code, b, extra)
    except (ValueError, KeyError) as e:
        _send(h, 409 if isinstance(e, ValueError) else 404, {"error": str(e).strip("'\"")}, extra)
    except Exception:
        import traceback
        print(now_iso(), "pricing api error", traceback.format_exc()[-1200:], flush=True)
        _send(h, 500, {"error": "internal error"}, extra)
    return True

def route(h, method, ctx, p, q):
    n = len(p)
    g = method == "GET"
    if n == 1 and p[0] == "analysis" and g:
        a = _analyze(ctx)
        a["mode"] = ctx.mode
        a["role"] = ctx.role
        L = _all_leads(ctx)
        a["leads_available"] = len(L)
        if L:
            for r in a["rows"]:
                if r["rec"]["action"] in ("none", "hold"):
                    continue
                o, pst = leads_src.leads_on_unit(L, r)
                r["leads"] = {"open": len(o), "past": len(pst)}
        return a
    if n == 1 and p[0] == "briefing" and g:
        a = _analyze(ctx)
        done = set(read_json(ctx.scope.p("triggers_done.json"), []) or [])
        ev = EV.read_events(ctx.tid, limit=2000)
        b = BR.build(a, ev, done)
        b["mode"] = ctx.mode
        return b
    if n == 1 and p[0] == "events" and g:
        days = int((q.get("days") or ["7"])[0])
        since = (datetime.datetime.now().astimezone() - datetime.timedelta(days=max(1, min(90, days)))).isoformat()
        sig = (q.get("significant") or ["1"])[0] != "0"
        ev = EV.read_events(ctx.tid, since_iso=since, only_significant=sig, limit=400)
        return {"events": ev, "note": "Price moves below the alert threshold are hidden unless significant=0. Events come from real sync captures and each unit's stored price history."}
    if n == 1 and p[0] == "sync" and g:
        return sync_health(ctx)
    if n == 1 and p[0] == "settings":
        if g:
            return {"settings": S.merged(_settings(ctx)), "spec": S.SPEC, "defaults": S.DEFAULTS}
        _need_mgr(ctx)
        clean, errs = S.validate(_body(h).get("settings") or {})
        if errs:
            raise PErr(400, "validation failed", errs)
        with lock():
            cur = _settings(ctx)
            cur.update(clean)
            atomic_write(ctx.scope.p("settings.json"), cur)
            ACT.audit(ctx.scope, ctx.actor, "settings.updated", "settings", None, clean)
        return {"settings": S.merged(cur)}
    if n == 1 and p[0] == "costs":
        if g:
            return {"costs": _costs(ctx)}
        _need_mgr(ctx)
        b = _body(h)
        vin = str(b.get("vin") or "")
        if not VIN_RE.match(vin):
            raise PErr(400, "vin required")
        vin = vin.upper()
        known = {u.get("vin") for u in (read_json(os.path.join(A.TENANTS_DIR, ctx.tid, "inventory.json"), {}) or {}).get("units", [])}
        if vin not in known:
            raise PErr(404, "unit not in your synced inventory")
        cost, floor, hb = _money_field(b.get("cost"), "cost"), _money_field(b.get("floor"), "floor"), _money_field(b.get("holdback"), "holdback", 0, 50000)
        with lock():
            c = _costs(ctx)
            if cost is None and floor is None and hb is None:
                c.pop(vin, None)
            else:
                c[vin] = {"cost": cost, "floor": floor, "holdback": hb, "note": str(b.get("note") or "")[:200], "updated_at": now_iso(), "updated_by": ctx.actor}
            atomic_write(ctx.scope.p("costs.json"), c)
            ACT.audit(ctx.scope, ctx.actor, "cost.updated", "unit", vin, {"has_cost": cost is not None, "has_floor": floor is not None})
        return {"ok": True}
    if n == 2 and p[0] == "costs" and p[1] == "import":
        if g:
            raise PErr(405, "POST only")
        _need_mgr(ctx)
        return import_costs(ctx, str(_body(h).get("csv") or ""))
    if n == 1 and p[0] == "actions" and g:
        return {"actions": ACT.list_actions(ctx.scope, (q.get("status") or [None])[0], (q.get("vin") or [None])[0])}
    if n == 2 and p == ["actions", "create"] and not g:
        _rl("create:" + ctx.scope.name, 60, 60)
        b = _body(h)
        vin = str(b.get("vin") or "").upper()
        if not VIN_RE.match(vin):
            raise PErr(400, "vin required")
        a = _analyze(ctx)
        row = next((r for r in a["rows"] if r["vin"] == vin), None)
        if not row:
            raise PErr(404, "unit not found")
        if b.get("price") not in (None, ""):        # dealer's own price: floor-guarded, never below the dealer's floor, never drafted as a no-op
            try: pr = round(float(str(b["price"]).replace(",", "").replace("$", "")))
            except ValueError: raise PErr(400, "price: a number is required")
            if not (500 <= pr <= 2_000_000): raise PErr(400, "price: between 500 and 2,000,000")
            if row["price"] and pr == round(row["price"]): raise PErr(409, "That is the current advertised price; nothing to draft.")
            fl, flwhy = A.floor_for({"msrp": row["msrp"]}, row["cost"], a["settings"])
            if fl is not None and pr < fl:
                raise PErr(409, f"${pr:,} is below your floor of ${fl:,.0f} ({flwhy}). Dealer Bot never drafts a price below the dealer's floor.")
            import copy
            row = copy.deepcopy(row)
            row["rec"]["target"] = pr; row["rec"]["change"] = pr - (row["price"] or pr)
            row["rec"]["action"] = "raise" if pr > (row["price"] or 0) else "match"
            row["rec"]["reasoning"] = list(row["rec"]["reasoning"]) + [f"Dealer-chosen price ${pr:,} (typed in the what-if tool)."]
        kinds = b.get("kinds")
        if kinds is not None and (not isinstance(kinds, list) or not set(kinds) <= {"reprice", "lead_match", "lead_followup"}):
            raise PErr(400, "kinds must be a subset of reprice, lead_match, lead_followup")
        if row.get("position") not in ("higher", "lower", "at_market"):
            # strict window-sticker rule: no shopper price-drop follow-ups unless a rival car matches option for option
            if kinds and set(kinds) & {"lead_match", "lead_followup"}:
                raise PErr(409, "Shopper follow-ups about a price change are only drafted when a rival car matches yours option for option on the window sticker. This unit has no exact sticker match.")
            kinds = ["reprice"]
        try:
            created = ACT.create_for_unit(ctx.scope, ctx.actor, row, ctx.cfg["store_name"], ctx.tid, _all_leads(ctx), None, kinds)
        except ValueError as e:
            raise PErr(409, str(e))
        tf = b.get("trigger_id")
        if tf:
            _mark_trigger(ctx, str(tf)[:120])
        return 201, {"created": created, "note": "Drafts are in the approval queue. Nothing was sent."}
    if n == 3 and p[0] == "actions" and not g:
        aid, act = p[1], p[2]
        if act == "approve":
            _need_mgr(ctx)
            return {"action": ACT.approve(ctx.scope, ctx.actor, aid, bool(_body(h).get("override_dependency")))}
        if act == "reject":
            _need_mgr(ctx)
            return {"action": ACT.reject(ctx.scope, ctx.actor, aid, _body(h).get("reason"))}
        if act == "edit":
            b = _body(h)
            return {"action": ACT.edit(ctx.scope, ctx.actor, aid, b.get("subject"), b.get("body"))}
    if n == 1 and p[0] == "audit" and g:
        return {"audit": ACT.audit_list(ctx.scope, 300, (q.get("entity_id") or [None])[0])}
    if n == 1 and p[0] == "value" and g:
        a = _analyze(ctx)
        sold = leads_src.sold_events(ctx.tid) if ctx.mode == "account" else []
        v = ACT.value_log(ctx.scope, ctx.tid, a["rows"], sold)
        return {"entries": v, "summary": {"accepted_changes": len(v), "with_outcomes": sum(1 for x in v if x["outcomes"]),
                                          "sold_recorded": sum(1 for x in v if any(o["kind"] in ("sold_lead", "manual_sold") for o in x["outcomes"]))},
                "empty_note": "No accepted price changes yet. When you approve a repricing suggestion it is logged here; outcomes appear only from real recorded events (a lead marked sold, or outcomes you enter). No lift or ROI is estimated."}
    if n == 3 and p[0] == "value" and p[2] == "outcome" and not g:
        _need_mgr(ctx)
        b = _body(h)
        return {"entry": ACT.add_outcome(ctx.scope, ctx.actor, p[1], b.get("kind"), b.get("note"))}
    if n == 1 and p[0] == "leads":
        if g:
            return {"leads": _all_leads(ctx), "platform_connected": ctx.mode == "account" and leads_src.available(ctx.tid)}
        b = _body(h)
        if b.get("example"):
            return add_example_leads(ctx)
        return add_manual_lead(ctx, b)
    if n == 2 and p[0] == "triggers" and p[1] == "done" and not g:
        _mark_trigger(ctx, str(_body(h).get("id") or "")[:120])
        return {"ok": True}
    raise PErr(404, "not found")

def _mark_trigger(ctx, tid_):
    if not tid_:
        return
    with lock():
        d = read_json(ctx.scope.p("triggers_done.json"), []) or []
        if tid_ not in d:
            d.append(tid_)
            atomic_write(ctx.scope.p("triggers_done.json"), d[-2000:])

def add_manual_lead(ctx, b):
    email = str(b.get("email") or "").strip()[:254]
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise PErr(400, "email looks invalid")
    first = re.sub(r"[\r\n<>]", "", str(b.get("first") or "").strip())[:60]
    if not first:
        raise PErr(400, "first name required")
    veh = b.get("vehicle") or {}
    if not isinstance(veh, dict) or not (veh.get("vin") or veh.get("model")):
        raise PErr(400, "vehicle needs a vin or model")
    v = {k: str(veh.get(k) or "")[:60] for k in ("vin", "stock", "year", "make", "model", "trim")}
    with lock():
        L = _manual_leads(ctx)
        if len(L) >= 300:
            raise PErr(409, "lead limit reached for this workspace")
        lead = {"id": "ml_" + secrets.token_hex(6), "created_at": now_iso(), "first": first, "last": re.sub(r"[\r\n<>]", "", str(b.get("last") or ""))[:60],
                "email": email, "vehicle": v, "status": "open", "origin": "entered by dealer", "source": "manual entry", "is_test": bool(b.get("test", False))}
        L.append(lead)
        atomic_write(ctx.scope.p("leads.json"), L)
        ACT.audit(ctx.scope, ctx.actor, "lead.added", "lead", lead["id"], {"vin": v.get("vin"), "model": v.get("model")})
    return 201, {"lead": lead}

def add_example_leads(ctx):
    """Sandbox only: adds clearly-fictional example leads (example.com addresses) attached to real units, to try the workflow."""
    if ctx.mode != "sandbox" or ctx.cfg.get("review"):
        raise PErr(403, "Example leads are only available in the demo sandbox")
    a = _analyze(ctx)
    cand = [r for r in a["rows"] if r["rec"]["action"] in ("match", "split") and r["cond"] == "new"][:3]
    if not cand:
        raise PErr(409, "no repricing candidates right now")
    names = [("Alex", "Example"), ("Sam", "Sample"), ("Jordan", "Fictional"), ("Casey", "Demo"), ("Riley", "Placeholder")]
    with lock():
        L = _manual_leads(ctx)
        L = [l for l in L if l.get("origin") != "example (fictional)"]
        k = 0
        for r in cand:
            for j in range(2):     # two open leads on the unit
                f, l = names[k % 5]; k += 1
                L.append({"id": "ex_" + secrets.token_hex(5), "created_at": now_iso(), "first": f, "last": l, "email": f"{f.lower()}.{l.lower()}@example.com",
                          "vehicle": {"vin": r["vin"], "stock": r["stock"], "year": str(r["year"]), "make": r["make"], "model": r["model"], "trim": r["trim"]},
                          "status": "open", "origin": "example (fictional)", "source": "example lead", "is_test": True})
            f, l = names[k % 5]; k += 1   # one past lead on same model, other unit
            L.append({"id": "ex_" + secrets.token_hex(5), "created_at": now_iso(), "first": f, "last": l, "email": f"{f.lower()}.{l.lower()}@example.com",
                      "vehicle": {"model": r["model"], "year": str(r["year"]), "trim": r["trim"]}, "status": "open", "origin": "example (fictional)", "source": "example lead", "is_test": True})
        atomic_write(ctx.scope.p("leads.json"), L)
        ACT.audit(ctx.scope, ctx.actor, "lead.examples_added", "lead", None, {"count": k})
    return 201, {"added": k, "note": "Fictional example leads (example.com addresses) attached to real units so you can try the workflow. Nothing can be sent."}

def import_costs(ctx, text):
    """CSV with header: vin (or stock),cost[,floor][,holdback]. Validated line by line; nothing invented."""
    if len(text) > 400_000:
        raise PErr(413, "csv too large")
    inv = (read_json(os.path.join(A.TENANTS_DIR, ctx.tid, "inventory.json"), {}) or {}).get("units", [])
    by_vin = {u["vin"].upper(): u["vin"] for u in inv if u.get("vin")}
    by_stock = {str(u.get("stock_number") or "").upper(): u["vin"] for u in inv if u.get("vin") and u.get("stock_number")}
    rd = csv.DictReader(io.StringIO(text))
    if not rd.fieldnames:
        raise PErr(400, "empty csv")
    fields = {f.strip().lower(): f for f in rd.fieldnames if f}
    if "cost" not in fields or not ({"vin", "stock"} & set(fields)):
        raise PErr(400, "header must include cost and vin (or stock); optional floor, holdback")
    ok, bad = 0, []
    with lock():
        c = _costs(ctx)
        for i, row in enumerate(rd, start=2):
            key = (row.get(fields.get("vin", ""), "") or "").strip().upper()
            vin = by_vin.get(key) if key else None
            if not vin:
                sk = (row.get(fields.get("stock", ""), "") or "").strip().upper()
                vin = by_stock.get(sk)
            if not vin:
                bad.append(f"line {i}: unit not found in your synced inventory"); continue
            try:
                cost = _money_field(row.get(fields["cost"]), "cost", allow_none=False)
                floor = _money_field(row.get(fields.get("floor", ""), None), "floor")
                hb = _money_field(row.get(fields.get("holdback", ""), None), "holdback", 0, 50000)
            except PErr as e:
                bad.append(f"line {i}: {e.msg}"); continue
            c[vin] = {"cost": cost, "floor": floor, "holdback": hb, "note": "csv import", "updated_at": now_iso(), "updated_by": ctx.actor}
            ok += 1
            if ok > 5000:
                break
        atomic_write(ctx.scope.p("costs.json"), c)
        ACT.audit(ctx.scope, ctx.actor, "cost.imported", "costs", None, {"ok": ok, "rejected": len(bad)})
    return {"imported": ok, "rejected": bad[:20], "rejected_count": len(bad)}

def sync_health(ctx):
    """Freshness and resync confirmation, from files only."""
    a = A.load_tenant(ctx.tid)
    st = S.merged(_settings(ctx))
    stores = [A.store_meta("own", a["cfg"]["store_name"], a["own"], st)] + [A.store_meta(cid, c["cfg"]["name"], c["doc"], st) for cid, c in a["comps"].items()]
    status = read_json(os.path.join(A.TENANTS_DIR, ctx.tid, "status.json"), {}) or {}
    last = status.get("last_run_finished")
    nxt = None
    if last:
        try:
            nxt = (datetime.datetime.fromisoformat(last) + datetime.timedelta(hours=6)).isoformat(timespec="seconds")
        except ValueError:
            pass
    robots = []
    for sid, r in (status.get("stores") or {}).items():
        lt = r.get("log_tail") or []
        robots.append({"store": sid, "requests": r.get("requests_made"), "duration_s": r.get("duration_s"), "platform": r.get("platform"), "status": r.get("status")})
    return {"stores": stores, "last_sync_finished": last, "next_expected_by": nxt, "interval_hours": 6,
            "resync": "Public demo stores are re-read every 6 hours by the sync loop; signed-up accounts by the platform scheduler. Each read honors robots.txt and the site's Crawl-delay (10 s on these sites, minimum 3 s), and uses at most 120 requests per store.",
            "alerts": [f"{s['name']}: data is {s['state'].replace('_', ' ')} (captured {s['captured_at']})" for s in stores if s["state"] != "fresh"] +
                      [f"{s['name']}: last sync {s['status']}" for s in stores if s["status"] not in ("ok", None)],
            "crawl": robots}
