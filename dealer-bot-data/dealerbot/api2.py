"""HTTP API v2 (/api/v2/...): accounts, sessions, tenant-scoped platform endpoints, lead intake.
Auth: HttpOnly session cookie (SameSite=Lax, Secure over HTTPS). CSRF: every authenticated state-changing request needs the
X-CSRF-Token header (per-session random) AND a same-origin Origin/Referer check AND JSON content type."""
import json, re, time, urllib.parse, traceback
from . import config, db, security, service, intake, providers, inventory, engine, timeutil
from .security import Invalid, LIMITER
from .service import ApiError
from .logs import log

COOKIE = "dbsid"
ID_RE = re.compile(r"^[A-Za-z]_[0-9a-f]{20}$")

def _cookies(h):
    out = {}
    for part in (h.headers.get("Cookie") or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out

def is_https(h):
    if config.secure_cookies_forced():
        return True
    if h.client_address[0] in ("127.0.0.1", "::1"):
        return (h.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower() == "https" or bool(h.headers.get("CF-Visitor") and "https" in h.headers.get("CF-Visitor"))
    return False

def base_url(h):
    host = h.headers.get("Host") or "localhost"
    return ("https" if is_https(h) else "http") + "://" + host

def set_cookie(h, tok):
    flags = f"{COOKIE}={tok}; Path=/; HttpOnly; SameSite=Lax; Max-Age={config.SESSION_TTL}" + ("; Secure" if is_https(h) else "")
    h._extra_headers.append(("Set-Cookie", flags))

def clear_cookie(h):
    h._extra_headers.append(("Set-Cookie", f"{COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0" + ("; Secure" if is_https(h) else "")))

def read_body(h, limit, ctypes=("application/json",)):
    ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if ctypes and ctype not in ctypes:
        raise ApiError(415, "Content-Type must be " + " or ".join(ctypes))
    try:
        n = int(h.headers.get("Content-Length") or "-1")
    except ValueError:
        n = -1
    if n < 0: raise ApiError(411, "Content-Length required")
    if n > limit: raise ApiError(413, f"body too large (max {limit} bytes)")
    return h.rfile.read(n)

def read_json(h, limit=config.MAX_JSON_BODY):
    raw = read_body(h, limit)
    try:
        j = json.loads(raw.decode("utf-8")) if raw else {}
    except (ValueError, UnicodeDecodeError):
        raise ApiError(400, "invalid JSON")
    if not isinstance(j, dict):
        raise ApiError(400, "JSON object expected")
    return j

def same_origin(h):
    org = h.headers.get("Origin")
    ref = h.headers.get("Referer")
    host = (h.headers.get("Host") or "").lower()
    src = org or ref
    if not src:
        return h.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none") and (org is None)
    try:
        return urllib.parse.urlsplit(src).netloc.lower() == host
    except ValueError:
        return False

def session_of(h):
    return service.load_session(_cookies(h).get(COOKIE))

def require(h, method, roles=None):
    s = session_of(h)
    if not s: raise ApiError(401, "Sign in required")
    if method != "GET":
        if not same_origin(h): raise ApiError(403, "Cross-site request blocked")
        if not security.eq(h.headers.get("X-CSRF-Token") or "", s["csrf"]): raise ApiError(403, "Missing or wrong CSRF token")
    if roles and s["role"] not in roles: raise ApiError(403, "Not allowed for your role")
    return s

def rate(key, limit, window, msg="Too many requests, slow down"):
    ok, retry = LIMITER.hit(key, limit, window)
    if not ok:
        raise ApiError(429, msg, [f"retry after {retry}s"])

def q1(q, k, default=None):
    v = q.get(k)
    return v[0] if v else default

def qint(q, k, default, lo, hi):
    try: return max(lo, min(hi, int(q1(q, k, default))))
    except (TypeError, ValueError): return default

def dispatch(h, method, path):
    """Returns True if handled. Exceptions become JSON errors."""
    h._extra_headers = []
    ip = h.client_ip()
    t0 = time.time()
    status = 200
    try:
        rate("ip:" + ip, 600, 60, "Rate limit: too many requests from this address")
        u = urllib.parse.urlsplit(h.path)
        q = urllib.parse.parse_qs(u.query, max_num_fields=20)
        parts = [p for p in path.split("/") if p][2:]      # drop api, v2
        out = route(h, method, parts, q, ip)
        code, obj = out if isinstance(out, tuple) else (200, out)
        status = code
        h.send_json(code, obj)
    except Invalid as e:
        status = 400; h.send_json(400, {"error": "validation failed", "details": e.details})
    except ApiError as e:
        status = e.code
        body = {"error": e.msg}
        if e.details: body["details"] = e.details
        h.send_json(e.code, body)
    except Exception:
        status = 500
        log("api_error", path=path, method=method, trace=traceback.format_exc()[-1500:])
        h.send_json(500, {"error": "internal error"})
    finally:
        log("request", method=method, path=path, status=status, ms=int((time.time() - t0) * 1000), ip=ip)
    return True

def route(h, method, p, q, ip):
    n = len(p)
    if method not in ("GET", "POST"):
        raise ApiError(405, "method not allowed")
    # ---------- public: intake (secret-authenticated) ----------
    if n == 3 and p[0] == "intake" and method == "POST":
        return intake_route(h, p[1], p[2], q, ip)
    if p == ["health"] and method == "GET":
        return health()
    if p and p[0] == "bdc":
        from .bdc import api as bdc_api
        out = bdc_api.public_route(h, method, p, q, ip, __import__(__name__, fromlist=["x"]))
        if out is not None:
            return out
    # ---------- auth ----------
    if p == ["auth", "signup"] and method == "POST":
        if not same_origin(h): raise ApiError(403, "Cross-site request blocked")
        rate("signup:" + ip, 5, 3600, "Too many sign-ups from this address; try again later")
        body = read_json(h)
        uid, tid, secret = service.signup(body, ip)
        jid = None
        try: jid = service.enqueue_sync(tid, uid, ip)
        except Exception as e: log("sync_enqueue_failed", tenant=tid, error=str(e)[:100])
        tok, csrf = service.create_session(uid, tid)
        set_cookie(h, tok)
        log("signup", tenant=tid)
        return 201, {"ok": True, "csrf": csrf, "tenant_id": tid, "job_id": jid, "intake_secret": secret,
                     "intake_secret_note": "Shown once. Put it in the X-Lead-Secret header of your lead provider or CRM feed. You can rotate it in Setup."}
    if p == ["auth", "login"] and method == "POST":
        if not same_origin(h): raise ApiError(403, "Cross-site request blocked")
        body = read_json(h)
        em = str(body.get("email") or "").strip().lower()[:254]
        rate("login-ip:" + ip, 30, 900, "Too many sign-in attempts; try again in a few minutes")
        if LIMITER.count("login-fail:" + em, 900) >= 8:
            raise ApiError(429, "Too many failed attempts for this account; try again in 15 minutes")
        try:
            uid, tid = service.login(em, body.get("password"), ip)
        except ApiError as e:
            if e.code == 401: LIMITER.hit("login-fail:" + em, 1000, 900)
            raise
        from .bdc import mfa as _mfa
        if _mfa.enabled(uid):                         # second factor (TOTP) when the user enrolled
            if not body.get("totp"):
                raise ApiError(401, "MFA code required", ["mfa_required"])
            if not _mfa.verify(uid, body.get("totp")):
                LIMITER.hit("login-fail:" + em, 1000, 900)
                db.audit(tid, uid, "login.mfa_failed", "user", uid, {}, ip)
                raise ApiError(401, "Wrong or reused MFA code")
        LIMITER.clear("login-fail:" + em)
        tok, csrf = service.create_session(uid, tid)
        set_cookie(h, tok)
        return {"ok": True, "csrf": csrf}
    if p == ["auth", "accept-invite"] and method == "POST":
        if not same_origin(h): raise ApiError(403, "Cross-site request blocked")
        rate("invite:" + ip, 10, 3600)
        body = read_json(h)
        uid, tid = service.accept_invite(str(body.get("token") or ""), body.get("name"), body.get("password"), ip)
        tok, csrf = service.create_session(uid, tid)
        set_cookie(h, tok)
        return {"ok": True, "csrf": csrf}
    if p == ["auth", "logout"] and method == "POST":
        s = session_of(h)
        if s:
            if not same_origin(h) or not security.eq(h.headers.get("X-CSRF-Token") or "", s["csrf"]): raise ApiError(403, "Missing or wrong CSRF token")
            service.destroy_session(_cookies(h).get(COOKIE))
        clear_cookie(h)
        return {"ok": True}
    if p == ["auth", "me"] and method == "GET":
        s = session_of(h)
        if not s: return 200, {"signed_in": False}
        t = service.tenant_row(s["tenant_id"])
        return {"signed_in": True, "csrf": s["csrf"], "user": {"id": s["user_id"], "name": s["name"], "email": s["email"], "role": s["role"]},
                "tenant": service.public_tenant(t, s["role"]), "rev": t["rev"], "providers": providers.status()}
    # ---------- everything below: signed in, scoped to the session's tenant ----------
    s = require(h, method)
    tid = s["tenant_id"]
    def mgr():
        if s["role"] != "manager": raise ApiError(403, "Managers only")
    if p and p[0] == "bdc":
        from .bdc import api as bdc_api, rbac as _rbac
        try:
            return bdc_api.route(h, method, p[1:], q, ip, s, __import__(__name__, fromlist=["x"]))
        except _rbac.Denied as e:
            raise ApiError(403, str(e))
    def perm(x):                                       # server-side RBAC on the legacy routes that decide what customers get
        from .bdc import rbac as _rbac
        try: _rbac.need(s, x)
        except _rbac.Denied as e: raise ApiError(403, str(e))
    if p == ["rev"] and method == "GET":
        r = db.one("SELECT rev FROM tenants WHERE id=?", (tid,))
        return {"rev": r["rev"]}
    if p == ["leads"] and method == "GET":
        return service.list_leads(tid, q1(q, "status"), (q1(q, "q") or "")[:80] or None, q1(q, "source"), qint(q, "limit", 100, 1, 200), qint(q, "offset", 0, 0, 100000))
    if p == ["leads", "test"] and method == "POST":
        body = read_json(h)
        lid = service.send_test_lead(s, body, ip)
        return 201, {"lead_id": lid, "note": "This is a TEST lead. Its drafts go to the test outbox only; nothing is sent to anyone."}
    if n == 2 and p[0] == "leads" and method == "GET":
        d = service.lead_detail(tid, p[1])
        db.run("UPDATE leads SET unread=0 WHERE id=? AND tenant_id=? AND unread=1", (p[1], tid))
        return d
    if n == 3 and p[0] == "leads" and p[2] == "action" and method == "POST":
        service.lead_action(s, p[1], read_json(h), ip); return {"ok": True}
    if n == 3 and p[0] == "leads" and p[2] == "reply" and method == "POST":
        b = read_json(h)
        return service.log_inbound(tid, p[1], b.get("text"), "email" if b.get("channel") != "sms" else "sms", s["user_id"], ip)
    if p == ["drafts"] and method == "GET":
        return service.list_drafts(tid, q1(q, "status", "open"), qint(q, "limit", 100, 1, 200))
    if n == 3 and p[0] == "drafts" and method == "POST":
        did, act = p[1], p[2]
        if act == "edit": service.edit_draft(s, did, read_json(h), ip); return {"ok": True}
        if act == "regenerate": service.regenerate(s, did, ip); return {"ok": True}
        if act == "reject": perm("approvals.decide"); read_json(h); service.reject_draft(s, did, ip); return {"ok": True}
        if act == "approve":
            perm("approvals.decide"); read_json(h)
            rate("approve:" + s["user_id"], 120, 60)
            return {"ok": True, "result": service.approve_draft(s, did, ip)}
    if p == ["appointments"] and method == "GET":
        return service.list_appts(tid)
    if p == ["appointments"] and method == "POST":
        return 201, {"id": service.create_appt(s, read_json(h), ip)}
    if n == 2 and p[0] == "appointments" and method == "POST":
        service.update_appt(s, p[1], read_json(h), ip); return {"ok": True}
    if p == ["inventory"] and method == "GET":
        r = inventory.search(tid, q1(q, "condition"), (q1(q, "q") or "")[:60] or None, qint(q, "limit", 50, 1, 200), qint(q, "offset", 0, 0, 100000))
        return r if r else {"units": [], "total": 0, "counts": None, "captured_at": None}
    if p == ["pricing"] and method == "GET":
        return service.pricing(tid)
    if p == ["metrics"] and method == "GET":
        d = qint(q, "days", 0, 0, 365)
        return service.metrics(tid, d or None)
    if p == ["checklist"] and method == "GET":
        return {**service.checklist(tid), "providers": providers.status()}
    if p == ["sync"] and method == "GET":
        return service.sync_state(tid)
    if p == ["sync"] and method == "POST":
        mgr(); read_json(h)
        rate("sync:" + tid, 6, 3600, "Sync was started too often; try again later")
        try: jid = service.enqueue_sync(tid, s["user_id"], ip)
        except RuntimeError as e: raise ApiError(503, str(e))
        return 202, {"job_id": jid}
    if p == ["intake"] and method == "GET":
        mgr(); return service.intake_info(service.tenant_row(tid), base_url(h))
    if p == ["intake", "rotate"] and method == "POST":
        read_json(h); return {"secret": service.rotate_secret(s, ip), "note": "Shown once. The old secret stopped working."}
    if p == ["settings"] and method == "GET":
        return service.public_tenant(service.tenant_row(tid), s["role"])
    if p == ["settings"] and method == "POST":
        service.update_settings(s, read_json(h), ip); return {"ok": True}
    if p == ["team"] and method == "GET":
        return service.team(tid)
    if p == ["team", "invite"] and method == "POST":
        b = read_json(h)
        tok = service.create_invite(s, b.get("email"), b.get("role"), ip)
        return 201, {"invite_link": base_url(h) + "/app/live/#/join/" + tok, "note": "Send this link to your teammate yourself; it expires in 7 days. Dealer Bot does not email it."}
    if n == 3 and p[0] == "team" and p[2] == "remove" and method == "POST":
        read_json(h); service.remove_member(s, p[1], ip); return {"ok": True}
    if p == ["audit"] and method == "GET":
        mgr(); return service.audit_list(tid, qint(q, "limit", 100, 1, 300))
    if p == ["outbox"] and method == "GET":
        return service.outbox_list(tid)
    raise ApiError(404, "not found")

def health():
    ok, detail = True, {}
    try:
        db.one("SELECT 1"); detail["db"] = "ok"
    except Exception as e:
        ok = False; detail["db"] = "error: " + type(e).__name__
    from . import jobsvc
    detail.update(queue=jobsvc.job_q.qsize(), version=config.VERSION, tenants=db.one("SELECT COUNT(*) n FROM tenants")["n"] if ok else None)
    detail["scheduler_last_tick"] = SCHED.get("last")
    return (200 if ok else 503), {"ok": ok, "time": timeutil.iso(time.time()), **detail}

SCHED = {"last": None}

# ---------------------------------------------------------------------------------------------------------
# lead intake (public, per-tenant secret)
# ---------------------------------------------------------------------------------------------------------
def intake_route(h, key, kind, q, ip):
    if not re.match(r"^k[0-9a-f]{16}$", key or "") or kind not in ("adf", "json", "email"):
        raise ApiError(404, "not found")
    rate("intake-ip:" + ip, 120, 60, "Rate limit: too many lead posts from this address")
    t = service.tenant_by_key(key)
    presented = h.headers.get("X-Lead-Secret") or (q.get("secret") or [""])[0]
    if not t or not service.check_secret(t, presented):
        rate("intake-bad:" + ip, 20, 900, "Too many bad credentials")
        LIMITER.hit("intake-bad:" + ip, 1000, 900)
        raise ApiError(401, "missing or wrong lead secret")
    rate("intake-t:" + t["id"], 600, 60, "Rate limit: too many leads for this dealership per minute")
    if kind == "adf":
        raw = read_body(h, config.MAX_INTAKE_BODY, ("application/xml", "text/xml", "text/plain"))
        lead = intake.parse_adf(raw)
        lid, dup = service.create_lead(t["id"], lead, "adf", None, False, ip, raw)
        return (200 if dup else 201), {"ok": True, "lead_id": lid, "duplicate": dup}
    if kind == "json":
        raw = read_body(h, config.MAX_INTAKE_BODY)
        try: obj = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError): raise ApiError(400, "invalid JSON")
        lead = intake.parse_json_lead(obj)
        lid, dup = service.create_lead(t["id"], lead, "json", None, False, ip, raw)
        return (200 if dup else 201), {"ok": True, "lead_id": lid, "duplicate": dup}
    raw = read_body(h, config.MAX_EMAIL_BODY, ("message/rfc822", "text/plain", "application/octet-stream"))
    return process_inbound_email(t, raw, ip)

def process_inbound_email(t, raw, ip=None):
    r = intake.parse_email(raw)
    if r["kind"] == "ignore":
        db.audit(t["id"], None, "email.ignored", "email", None, {"reason": r["reason"]}, ip)
        return 200, {"ok": True, "result": "ignored", "reason": r["reason"]}
    if r["kind"] == "lead":
        lid, dup = service.create_lead(t["id"], r["lead"], "email", None, False, ip, raw)
        return (200 if dup else 201), {"ok": True, "result": "lead", "lead_id": lid, "duplicate": dup}
    lid = service.find_lead_by_email(t["id"], r["from"])
    if not lid:
        db.audit(t["id"], None, "email.unmatched_reply", "email", None, {"from": r["from"]}, ip)
        return 200, {"ok": True, "result": "ignored", "reason": "reply from an unknown sender"}
    out = service.log_inbound(t["id"], lid, r["text"] or "(empty reply)", "email", None, ip)
    return 200, {"ok": True, "result": "reply", "lead_id": lid, **out}
