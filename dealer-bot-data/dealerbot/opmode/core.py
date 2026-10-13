"""'Sign in as the dealer' operator: Dealer Bot signs in to VinSolutions / Tekion / vAuto with the dealership's own login and works
inside the web app the way a staff member would (headless system Chrome via Playwright, one isolated browser context per store per platform).
Rules:
  * Credentials and browser sessions are encrypted at rest in the per-store vault (AES-256-GCM); only dbx.connectors decrypts. Never returned.
  * Only the GM adds, replaces or deletes a login. Every use is audit-logged (who, platform, action, when).
  * READ actions (inventory, leads) may run on a schedule. WRITE actions inside a vendor system always wait for manager approval
    and are audit-logged with a screenshot of the vendor's confirmation. Sending to customers through a CRM stays OFF by default.
  * MFA: Dealer Bot pauses and raises a 'Needs your code' task; a manager types the code. Captchas become 'needs a person' tasks.
    Dealer Bot never tries to bypass MFA or captchas.
  * Adapters are driven by selector maps (operator/maps/*.json). They have only been exercised against a LOCAL MOCK
    (operator/mock_platform.py). Real vendor sign-in is switched OFF on the server (DEALERBOT_OPERATOR_REAL=1 enables it) and
    every map is 'Unverified until first real login'."""
import os, json, time, random, re, threading, secrets, datetime, urllib.parse, base64
from ..dbx import vault
from ..pricing.store import read_json, atomic_write, now_iso, append_jsonl, read_jsonl

MAP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "maps")
PLATFORMS = {"vinsolutions": "VinSolutions", "tekion": "Tekion", "vauto": "vAuto", "website_admin": "Website admin"}
ADAPTER_PLATFORMS = ("vinsolutions", "tekion", "vauto")
MANAGERS = ("gm", "gsm", "sales_mgr", "used_mgr", "internet_mgr")
CONSENT_TEXT = "I'm authorized to grant Dealer Bot access to this account on behalf of the dealership."
TERMS_NOTE = ("Some vendors' terms limit automated access or shared logins. Check your agreement or ask your vendor rep; "
              "we recommend a dedicated Dealer Bot user seat with only the permissions it needs.")
STATUS_LABEL = {"not_connected": "Not connected", "saved_unverified": "Credentials saved, login not yet verified", "signing_in": "Signing in…",
                "signed_in": "Signed in", "needs_code": "Needs code", "needs_person": "Needs a person (captcha)", "login_failed": "Login failed",
                "saved_only": "Credentials saved (not used yet)"}
_locks, _codes, _events, _rate = {}, {}, {}, {}
_glock = threading.RLock()

class OpErr(Exception):
    def __init__(self, code, msg, details=None): self.code, self.msg, self.details = code, msg, details
class _Stop(Exception): pass

def _delay_range():
    v = os.environ.get("DEALERBOT_OPERATOR_DELAY")
    if v is not None:
        try: a = float(v); return (a, a * 2.5)
        except ValueError: pass
    return (0.8, 2.6)
def mfa_wait(): return float(os.environ.get("DEALERBOT_OPERATOR_MFA_WAIT") or 600)
def real_enabled(): return os.environ.get("DEALERBOT_OPERATOR_REAL") == "1"
def mock_origin():
    v = os.environ.get("DEALERBOT_OPERATOR_MOCK_ORIGIN")
    if not v:
        try: v = open(os.path.join(os.path.dirname(vault.STATE), "operator_mock_origin")).read().strip()
        except OSError: v = None
    return v.rstrip("/") if v else None

def load_map(p):
    if p not in ADAPTER_PLATFORMS: return None
    with open(os.path.join(MAP_DIR, p + ".json")) as f: return json.load(f)

# ------------------------------------------------------------------ state + audit
def _dir(tid):
    if not vault.TID_RE.match(tid or ""): raise OpErr(404, "tenant not found")
    d = os.path.join(vault.STATE, tid); os.makedirs(d, exist_ok=True); return d
def _sp(tid): return os.path.join(_dir(tid), "operator.json")
def _state(tid): return read_json(_sp(tid), {}) or {}
def _save(tid, st): atomic_write(_sp(tid), st)
def _upd(tid, fn):
    with _glock:
        st = _state(tid); r = fn(st); _save(tid, st); return r
def _plat(st, p): return st.setdefault("platforms", {}).setdefault(p, {"status": "not_connected"})
def _set_status(tid, p, status, reason=None, **kw):
    def f(st):
        x = _plat(st, p); x.update(status=status, reason=reason, status_at=now_iso(), **kw)
    _upd(tid, f)

def audit(tid, who, platform, action, result=None, detail=None):
    append_jsonl(os.path.join(_dir(tid), "operator_audit.jsonl"), {"at": now_iso(), "who": who or "Dealer Bot", "platform": platform, "action": action, "result": result, **({"detail": detail} if detail else {})})
def audit_list(tid, n=60): return list(reversed(read_jsonl(os.path.join(_dir(tid), "operator_audit.jsonl"))[-n:]))

def mask(u):
    u = str(u or "")
    return (u[:1] + "•••" + u[-1:]) if len(u) > 2 else "•••"

# ------------------------------------------------------------------ URL gate (never let a dealer point the browser anywhere else)
def _host_ok(host, allowed): return any(host == a or host.endswith("." + a) for a in allowed)
def check_url(p, url, ctx=None, for_run=False):
    """Returns 'mock' or 'real'. Raises OpErr when the address is not this platform's own site (or the local mock in test/QA mode)."""
    url = (url or "").strip()
    mo = mock_origin()
    if mo and (url == mo or url.startswith(mo + "/")): return "mock"
    pu = urllib.parse.urlparse(url)
    if pu.scheme != "https" or not pu.hostname or pu.username or pu.password: raise OpErr(400, "validation failed", ["login_url: an https:// address on the vendor's own site, with no login inside it"])
    if p == "website_admin":
        site = ""
        try:
            from ..pricing import api as PA
            site = urllib.parse.urlparse((read_json(os.path.join(PA.A.TENANTS_DIR, ctx.tid, "config.json"), {}) or {}).get("website_url") or "").hostname or ""
        except Exception: pass
        dom = re.sub(r"^www\.", "", site)
        if not dom or not _host_ok(pu.hostname, [dom]): raise OpErr(400, "validation failed", ["login_url: must be on your own website's domain (" + (dom or "set your website first") + ")"])
        return "real"
    m = load_map(p)
    if not _host_ok(pu.hostname, m["allowed_hosts"]): raise OpErr(400, "validation failed", [f"login_url: must be on {m['name']}'s own site ({', '.join(m['allowed_hosts'])})"])
    if for_run and not real_enabled():
        raise OpErr(409, f"Real {m['name']} sign-in is switched off on this server until the adapter is verified with a real dealer account. Your login is saved and encrypted; nothing was sent to {m['name']}.")
    return "real"

# ------------------------------------------------------------------ credentials (GM only)
def save_credentials(ctx, p, body):
    if ctx.mode != "account": raise OpErr(403, "The DEMO store cannot store logins. Create your store first.")
    if ctx.role != "gm": raise PermissionError("Only the General Manager (owner) can add, replace or delete a login")
    if p not in PLATFORMS: raise OpErr(404, "unknown platform")
    errs = []
    user, pw = str(body.get("username") or "").strip(), str(body.get("password") or "")
    staff = str(body.get("staff_user") or "").strip()[:80]
    if not user or len(user) > 200: errs.append("username: required")
    if not pw or len(pw) > 400: errs.append("password: required")
    if not staff: errs.append("staff_user: the name of the staff user this account belongs to")
    if body.get("consent") is not True: errs.append("consent: " + CONSENT_TEXT)
    url = str(body.get("login_url") or "").strip() or (load_map(p) or {}).get("default_login_url")
    if p == "website_admin" and not url: errs.append("login_url: your website admin sign-in address")
    extra = set(body) - {"username", "password", "staff_user", "consent", "login_url"}
    if extra: errs.append("unknown fields: " + ", ".join(sorted(extra))[:80])
    kind = None
    if not errs and url:
        try: kind = check_url(p, url, ctx)
        except OpErr as e: errs += e.details or [e.msg]
    if errs: raise OpErr(400, "validation failed", errs)
    vault.put_secret(ctx.tid, "op_" + p, {"username": user, "password": pw})
    vault.delete_secret(ctx.tid, "op_" + p + "_session")
    def f(st):
        x = _plat(st, p)
        x.clear(); x.update(status="saved_only" if p == "website_admin" else "saved_unverified", reason=None, saved_at=now_iso(), saved_by=ctx.actor, staff_user=staff,
                            login_url=url, target=kind, user_hint=mask(user), consent={"at": now_iso(), "by": ctx.actor, "text": CONSENT_TEXT}, status_at=now_iso())
    _upd(ctx.tid, f)
    audit(ctx.tid, ctx.actor, p, "credential.saved", "encrypted", {"staff_user": staff, "target": kind})
    body.clear()
    return status(ctx)

def disconnect(ctx, p):
    if ctx.mode != "account": raise OpErr(403, "The DEMO store has no logins.")
    if ctx.role != "gm": raise PermissionError("Only the General Manager (owner) can delete a login")
    if p not in PLATFORMS: raise OpErr(404, "unknown platform")
    vault.delete_secret(ctx.tid, "op_" + p); vault.delete_secret(ctx.tid, "op_" + p + "_session")
    def f(st):
        st.setdefault("platforms", {})[p] = {"status": "not_connected", "disconnected_at": now_iso(), "disconnected_by": ctx.actor}
        for t in st.get("tasks", []):
            if t["platform"] == p and t["status"] == "open": t["status"] = "cancelled"
    _upd(ctx.tid, f)
    audit(ctx.tid, ctx.actor, p, "credential.deleted", "wiped (login and stored session)")
    return status(ctx)

def set_schedule(ctx, p, hours):
    if ctx.mode != "account" or ctx.role not in ("gm", "gsm"): raise PermissionError("Only the GM or GSM can schedule reads")
    try: h = int(hours)
    except (TypeError, ValueError): raise OpErr(400, "validation failed", ["hours: 0 (off), 6, 12 or 24"])
    if h not in (0, 6, 12, 24): raise OpErr(400, "validation failed", ["hours: 0 (off), 6, 12 or 24"])
    _upd(ctx.tid, lambda st: _plat(st, p).update(read_every_hours=h))
    audit(ctx.tid, ctx.actor, p, "read.schedule", f"every {h} h" if h else "off")
    return status(ctx)

def set_customer_sends(ctx, on):
    if ctx.mode != "account" or ctx.role != "gm": raise PermissionError("Only the General Manager can change this")
    _upd(ctx.tid, lambda st: st.update(allow_customer_sends=bool(on)))
    audit(ctx.tid, ctx.actor, "all", "settings.customer_sends", "on" if on else "off")
    return status(ctx)

def status(ctx):
    st = _state(ctx.tid) if not ctx.demo else {}
    out = []
    for p, name in PLATFORMS.items():
        x = (st.get("platforms") or {}).get(p) or {"status": "not_connected"}
        m = load_map(p)
        s = x.get("status") or "not_connected"
        lab = STATUS_LABEL.get(s, s)
        if s == "signed_in" and x.get("last_verified"): lab = "Signed in (last verified " + _ct(x["last_verified"]) + ")"
        if s == "login_failed" and x.get("reason"): lab = "Login failed (" + x["reason"][:80] + ")"
        out.append({"platform": p, "name": name, "status": "demo" if ctx.demo else s, "label": "DEMO: not connected" if ctx.demo else lab, "reason": x.get("reason"),
                    "saved": ("•••• saved " + _ct(x["saved_at"])) if x.get("saved_at") and s != "not_connected" else None, "saved_by": x.get("saved_by"),
                    "staff_user": x.get("staff_user"), "user_hint": x.get("user_hint"), "login_url": x.get("login_url"), "target": x.get("target"),
                    "last_verified": x.get("last_verified"), "read_every_hours": x.get("read_every_hours", 0), "last_read": x.get("last_read") or {},
                    "map_verified": bool(x.get("map_verified")), "map_note": (m or {}).get("verified_note") if m else "No adapter: stored only. Website reads use your public site.",
                    "discovery": x.get("discovery"), "default_login_url": (m or {}).get("default_login_url"), "adapter": p in ADAPTER_PLATFORMS,
                    "writes": sorted((m or {}).get("writes", {}).keys())})
    tasks = [t for t in st.get("tasks", []) if t["status"] == "open"]
    writes = list(reversed(st.get("writes", [])))[:40]
    for w in writes: w.pop("shot_path", None)
    return {"platforms": out, "tasks": tasks, "writes": writes, "jobs": list(reversed(st.get("jobs", [])))[:20], "allow_customer_sends": bool(st.get("allow_customer_sends")),
            "real_signin_enabled": real_enabled(), "consent_text": CONSENT_TEXT, "terms_note": TERMS_NOTE, "demo": ctx.demo,
            "can_manage_logins": ctx.mode == "account" and ctx.role == "gm", "can_approve": ctx.mode == "account" and ctx.role in MANAGERS,
            "audit": audit_list(ctx.tid, 30) if (ctx.mode == "account" and ctx.role in ("gm", "gsm")) else []}

def _ct(iso):
    try: return datetime.datetime.fromisoformat(iso).astimezone().strftime("%b %-d, %-I:%M %p")
    except Exception: return str(iso)

# ------------------------------------------------------------------ jobs
def enqueue(tid, p, kind, params=None, who=None, wait=False):
    if p not in ADAPTER_PLATFORMS: raise OpErr(400, "This platform has no sign-in adapter")
    st = _state(tid); x = (st.get("platforms") or {}).get(p) or {}
    if x.get("status") in (None, "not_connected"): raise OpErr(409, "Save a login for this platform first")
    check_url(p, x.get("login_url"), for_run=True)
    jid = "j_" + secrets.token_hex(6)
    job = {"id": jid, "platform": p, "kind": kind, "status": "queued", "at": now_iso(), "by": who, "params": {k: v for k, v in (params or {}).items() if k != "code"}}
    def f(s): s.setdefault("jobs", []).append(job); s["jobs"] = s["jobs"][-40:]
    _upd(tid, f)
    t = threading.Thread(target=_run_job, args=(tid, p, jid, kind, params or {}, who), daemon=True); t.start()
    if wait: t.join(wait if isinstance(wait, (int, float)) and wait is not True else 120)
    return jid

def _job_upd(tid, jid, **kw):
    def f(s):
        for j in s.get("jobs", []):
            if j["id"] == jid: j.update(kw)
    _upd(tid, f)

def _human(): a, b = _delay_range(); time.sleep(random.uniform(a, b) if b > 0 else 0)
def _rate_ok(tid, p, n=1, limit=150):
    k = (tid, p); now = time.time()
    with _glock:
        q = [t for t in _rate.get(k, []) if t > now - 3600]
        if len(q) + n > limit: _rate[k] = q; return False
        _rate[k] = q + [now] * n; return True

def _base(login_url):
    pu = urllib.parse.urlparse(login_url); path = pu.path.rstrip("/")
    if path.endswith("/login"): path = path[: -len("/login")]
    return f"{pu.scheme}://{pu.netloc}{path}"

class Adapter:
    """One platform, one store, one isolated browser context. Interface: login(), read_inventory(), read_leads(), schedule_appointment(),
    log_activity(), send_follow_up(), push_price(), change_lead_status(). All selectors come from the platform's map."""
    def __init__(self, tid, p, page, who):
        self.tid, self.p, self.page, self.who = tid, p, page, who
        self.m = load_map(p); x = (_state(tid).get("platforms") or {}).get(p) or {}
        self.login_url = x.get("login_url") or self.m["default_login_url"]; self.base = _base(self.login_url); self.relogins = 0
    def _q(self, sel):
        try: return self.page.query_selector(sel)
        except Exception: return None
    def _wait_any(self, keys, timeout=20):
        L = self.m["login"]; end = time.time() + timeout
        while time.time() < end:
            for k in keys:
                if self._q(L[k]): return k
            time.sleep(0.25)
        return None
    def _goto(self, url):
        if not _rate_ok(self.tid, self.p): raise _Stop("rate limit: too many actions this hour; Dealer Bot spaces its work out like a person")
        _human(); self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
    def _signed_in(self): return bool(self._q(self.m["login"]["logged_in"]))
    def login(self):
        L = self.m["login"]
        _set_status(self.tid, self.p, "signing_in")
        from ..dbx import connectors as C
        cred = C.operator_credentials(self.tid, self.p, self.who, "login")
        try:
            self._goto(self.login_url)
            if self._signed_in(): return self._ok()
            self.page.fill(L["username"], cred["username"]); _human()
            self.page.fill(L["password"], cred["password"]); _human()
            self.page.click(L["submit"])
        finally:
            cred.clear()
        k = self._wait_any(["logged_in", "mfa_input", "captcha", "error"])
        if k == "captcha": return self._task("captcha", "Needs a person: the sign-in page shows a captcha. Dealer Bot does not solve captchas. Sign in once yourself, or ask the vendor to whitelist the Dealer Bot seat.")
        if k == "error": return self._fail((self._q(L["error"]).inner_text() or "rejected")[:120])
        if k == "mfa_input": return self._mfa()
        if k == "logged_in": return self._ok()
        return self._fail("no signed-in page after submitting the login (selectors may need updating)")
    def _ok(self):
        _set_status(self.tid, self.p, "signed_in", last_verified=now_iso())
        audit(self.tid, self.who, self.p, "login", "signed in"); return True
    def _fail(self, reason):
        _set_status(self.tid, self.p, "login_failed", reason)
        audit(self.tid, self.who, self.p, "login", "failed: " + reason); raise _Stop("login failed: " + reason)
    def _task(self, kind, msg):
        tid_ = "t_" + secrets.token_hex(6)
        task = {"id": tid_, "platform": self.p, "kind": kind, "status": "open", "created_at": now_iso(), "message": msg,
                "title": ("Needs your code: " if kind == "mfa" else "Needs a person: ") + PLATFORMS[self.p]}
        def f(s): s.setdefault("tasks", []).append(task); s["tasks"] = s["tasks"][-50:]
        _upd(self.tid, f)
        _set_status(self.tid, self.p, "needs_code" if kind == "mfa" else "needs_person", msg[:160])
        audit(self.tid, self.who, self.p, "login", "paused: " + kind, {"task": tid_})
        if kind != "mfa": raise _Stop(msg)
        return tid_
    def _mfa(self):
        L = self.m["login"]
        t = self._task("mfa", f"{PLATFORMS[self.p]} asked for a sign-in code. Enter the code from the account owner's phone or email to continue.")
        ev = threading.Event(); _events[t] = ev
        got = ev.wait(mfa_wait())
        code = _codes.pop(t, None); _events.pop(t, None)
        if not got or not code:
            _close_task(self.tid, t, "expired"); return self._fail("sign-in code not entered in time; press Verify again")
        self.page.fill(L["mfa_input"], code); code = None; _human(); self.page.click(L["mfa_submit"])
        k = self._wait_any(["logged_in", "error", "captcha"])
        _close_task(self.tid, t, "done")
        if k == "logged_in": return self._ok()
        if k == "captcha": return self._task("captcha", "Needs a person: a captcha appeared after the code.")
        return self._fail("the sign-in code was not accepted")
    def ensure(self, url):
        """Open a page; if the session expired (login form shown / signed-in marker missing), sign in again and retry once."""
        self._goto(url)
        if self._signed_in(): return
        self.relogins += 1; audit(self.tid, self.who, self.p, "session", "expired: signing in again")
        self.login(); self._goto(url)
        if not self._signed_in(): raise _Stop("still not signed in after re-login")
    def _rows(self, key):
        pg = self.m["pages"].get(key)
        if not pg: raise _Stop(f"{PLATFORMS[self.p]} has no {key} page in its map")
        self.ensure(self.base + pg["url"])
        out = []
        for r in self.page.query_selector_all(pg["row"])[:2000]:
            d = {}
            for f, sel in pg["fields"].items():
                e = r.query_selector(sel); d[f] = (e.inner_text().strip() if e else "")
            out.append(d)
        return out
    def read_inventory(self): return self._rows("inventory")
    def read_leads(self): return self._rows("leads")
    def _write(self, action, params, shot):
        w = self.m["writes"].get(action)
        if not w: raise _Stop(f"{PLATFORMS[self.p]} has no '{action}' screen in its map")
        url = self.base + w["url"].format(lead_ref=urllib.parse.quote(str(params.get("lead_ref") or ""), safe=""), vin=urllib.parse.quote(str(params.get("vin") or ""), safe=""))
        self.ensure(url)
        for f, sel in w["fill"].items():
            if params.get(f) in (None, ""): continue
            el = self._q(sel)
            if not el: raise _Stop(f"field '{f}' not found on the {action} screen (selector map needs updating)")
            if el.evaluate("e => e.tagName") == "SELECT": self.page.select_option(sel, str(params[f]))
            else: self.page.fill(sel, str(params[f]))
            _human()
        self.page.click(w["submit"])
        end = time.time() + 15; conf = None
        while time.time() < end and not conf: conf = self._q(w["confirm"]); time.sleep(0.25) if not conf else None
        os.makedirs(os.path.dirname(shot), exist_ok=True); self.page.screenshot(path=shot, full_page=False)
        if not conf: raise _Stop("no confirmation shown by the vendor screen (screenshot kept)")
        return conf.inner_text().strip()[:300]
    def schedule_appointment(self, params, shot): return self._write("schedule_appointment", params, shot)
    def log_activity(self, params, shot): return self._write("log_activity", params, shot)
    def send_follow_up(self, params, shot): return self._write("send_follow_up", params, shot)
    def push_price(self, params, shot): return self._write("push_price", params, shot)
    def change_lead_status(self, params, shot): return self._write("change_lead_status", params, shot)
    def discover(self):
        """Read-only discovery: which configured pages opened and which selectors matched."""
        res = {}
        for key, pg in self.m["pages"].items():
            try:
                self.ensure(self.base + pg["url"]); rows = self.page.query_selector_all(pg["row"])
                first = rows[0] if rows else None
                got = [f for f, sel in pg["fields"].items() if first and first.query_selector(sel)]
                res[key] = {"url": pg["url"], "opened": True, "rows": len(rows), "fields_matched": got, "fields_missing": [f for f in pg["fields"] if f not in got]}
            except _Stop: raise
            except Exception as e:
                res[key] = {"url": pg["url"], "opened": False, "error": type(e).__name__}
        return res

def _close_task(tid, task_id, st):
    def f(s):
        for t in s.get("tasks", []):
            if t["id"] == task_id: t["status"] = st; t["closed_at"] = now_iso()
    _upd(tid, f)

def submit_code(ctx, task_id, code):
    if ctx.mode != "account" or ctx.role not in MANAGERS: raise PermissionError("A manager enters sign-in codes")
    code = str(code or "").strip()
    if not re.match(r"^[A-Za-z0-9-]{4,12}$", code): raise OpErr(400, "validation failed", ["code: 4 to 12 letters or digits"])
    t = next((t for t in _state(ctx.tid).get("tasks", []) if t["id"] == task_id and t["status"] == "open"), None)
    if not t or task_id not in _events: raise OpErr(409, "That code request is no longer waiting. Press Verify again to start a new sign-in.")
    _codes[task_id] = code; _events[task_id].set()
    audit(ctx.tid, ctx.actor, t["platform"], "mfa.code_entered", "resuming sign-in")   # the code itself is never stored or logged
    return {"ok": True, "note": "Code passed to the waiting sign-in. It is not stored."}

def _ctx_for(tid):
    from ..profit import engine as EN
    from ..pricing.store import Scope
    from ..pricing import api as PA
    cfg = read_json(os.path.join(PA.A.TENANTS_DIR, tid, "config.json"), {}) or {}
    return EN.Ctx(tid, cfg, Scope(tid), "Dealer Bot operator", "gm", "account")

def _ingest_inventory(tid, p, rows):
    if p == "vauto":
        import csv, io
        from ..dbx import plugins as PG
        buf = io.StringIO(); w = csv.writer(buf)
        w.writerow(["VIN", "Stock #", "Year", "Make", "Model", "Series", "Odometer", "Price", "Unit Cost", "Age"])
        for r in rows: w.writerow([r.get("vin"), r.get("stock"), r.get("year"), r.get("make"), r.get("model"), r.get("trim"), r.get("miles"), r.get("price"), r.get("cost"), r.get("age")])
        res = PG.vauto_import(_ctx_for(tid), buf.getvalue(), via="Signed in to vAuto")
        return {"n": len(rows), "summary": res.get("summary")}
    atomic_write(os.path.join(_dir(tid), f"op_{p}_inventory.json"), {"captured_at": now_iso(), "units": rows[:2000], "source": f"Signed in to {PLATFORMS[p]}"})
    return {"n": len(rows), "summary": f"{len(rows)} units read from {PLATFORMS[p]} (kept as a snapshot; your website stays the source of advertised prices)."}

def _ingest_leads(tid, p, rows):
    from ..integrations.vinsolutions import store as vs
    new = 0
    for r in rows:
        parts = (r.get("vehicle") or "").split()
        veh = {"year": parts[0] if parts and parts[0].isdigit() else "", "make": parts[1] if len(parts) > 1 else "", "model": parts[2] if len(parts) > 2 else "", "trim": " ".join(parts[3:]) if len(parts) > 3 else ""}
        lead = {"first": r.get("first", "")[:80], "last": r.get("last", "")[:80], "email": r.get("email", "")[:200], "phone": r.get("phone", "")[:40], "vehicle": veh,
                "source": f"Signed in to {PLATFORMS[p]}: {r.get('source') or 'CRM'}"[:80], "comments": "", "request_date": r.get("received") or "", "external_id": r.get("id")}
        _rec, created = vs.add_lead(tid, lead, message_id=f"op:{p}:{r.get('id')}", received_at=r.get("received") or None)
        new += 1 if created else 0
    return {"n": len(rows), "new": new, "summary": f"{len(rows)} leads read from {PLATFORMS[p]}, {new} new in Dealer Bot."}

def _run_job(tid, p, jid, kind, params, who):
    lock = _locks.setdefault((tid, p), threading.Lock())
    with lock:
        _job_upd(tid, jid, status="running", started_at=now_iso())
        try:
            from playwright.sync_api import sync_playwright
            from ..dbx import connectors as C
            with sync_playwright() as pw:
                br = pw.chromium.launch(executable_path=os.environ.get("DEALERBOT_CHROME", "/usr/bin/google-chrome"), headless=True, args=["--disable-gpu", "--no-first-run"])
                try:
                    sess = C.operator_session(tid, p)
                    cx = br.new_context(storage_state=sess) if sess else br.new_context()
                    page = cx.new_page(); page.set_default_timeout(20000)
                    ad = Adapter(tid, p, page, who)
                    result = _do(ad, tid, p, jid, kind, params, who)
                    vault.put_secret(tid, "op_" + p + "_session", cx.storage_state())     # cookies, encrypted like the login
                    cx.close()
                finally:
                    br.close()
            _job_upd(tid, jid, status="done", finished_at=now_iso(), result=result, relogins=ad.relogins)
        except _Stop as e:
            _job_upd(tid, jid, status="stopped", finished_at=now_iso(), result={"note": str(e)[:300]})
            _after_write_fail(tid, kind, params, str(e))
        except Exception as e:
            _job_upd(tid, jid, status="error", finished_at=now_iso(), result={"note": type(e).__name__ + ": " + str(e)[:200]})
            audit(tid, who, p, "job." + kind, "error: " + type(e).__name__)
            _after_write_fail(tid, kind, params, type(e).__name__)

def _after_write_fail(tid, kind, params, why):
    if kind != "write": return
    def f(s):
        for w in s.get("writes", []):
            if w["id"] == params.get("write_id") and w["status"] in ("approved", "running"): w.update(status="failed", note=why[:200], finished_at=now_iso())
    _upd(tid, f)

def _do(ad, tid, p, jid, kind, params, who):
    if kind == "verify":
        ad.login()
        disc = ad.discover()
        tgt = ((_state(tid).get("platforms") or {}).get(p) or {}).get("target")
        ok = all(v.get("opened") and v.get("rows", 0) > 0 and not v.get("fields_missing") for v in disc.values())
        _upd(tid, lambda s: _plat(s, p).update(discovery={"at": now_iso(), "target": tgt, "pages": disc}, map_verified=bool(ok and tgt == "real")))
        audit(tid, who, p, "discovery", "read-only: " + ", ".join(f"{k} {'ok' if v.get('opened') else 'failed'}" for k, v in disc.items()))
        return {"note": "Signed in. Read-only discovery recorded which pages and selectors worked.", "discovery": disc}
    if kind in ("read_inventory", "read_leads"):
        rows = ad.read_inventory() if kind == "read_inventory" else ad.read_leads()
        res = _ingest_inventory(tid, p, rows) if kind == "read_inventory" else _ingest_leads(tid, p, rows)
        what = "inventory" if kind == "read_inventory" else "leads"
        _upd(tid, lambda s: _plat(s, p).setdefault("last_read", {}).update({what: {"at": now_iso(), "n": res["n"], "summary": res["summary"]}}))
        _set_status(tid, p, "signed_in", last_verified=now_iso())
        audit(tid, who, p, "read." + what, res["summary"])
        return res
    if kind == "write":
        wid = params["write_id"]; w = next(x for x in _state(tid).get("writes", []) if x["id"] == wid)
        shot = os.path.join(_dir(tid), "op_shots", wid + ".png")
        def run(s):
            for x in s.get("writes", []):
                if x["id"] == wid: x["status"] = "running"
        _upd(tid, run)
        conf = getattr(ad, w["action"])(w["params"], shot)
        def done(s):
            for x in s.get("writes", []):
                if x["id"] == wid: x.update(status="done", confirmation=conf, finished_at=now_iso(), shot=True, shot_path=shot)
        _upd(tid, done)
        _set_status(tid, p, "signed_in", last_verified=now_iso())
        audit(tid, who, p, "write." + w["action"], "done: " + conf[:120], {"write": wid, "approved_by": w.get("approved_by"), "screenshot": os.path.basename(shot)})
        return {"confirmation": conf}
    raise _Stop("unknown job")

# ------------------------------------------------------------------ write requests (always manager-approved)
WRITE_LABEL = {"schedule_appointment": "Schedule an appointment", "log_activity": "Log an activity note", "send_follow_up": "Send a follow-up to the shopper",
               "push_price": "Change the price", "change_lead_status": "Change the lead status"}
def request_write(ctx, p, action, params):
    if ctx.mode != "account": raise OpErr(403, "The DEMO store cannot act inside vendor systems.")
    m = load_map(p)
    if not m or action not in m["writes"]: raise OpErr(400, f"{PLATFORMS.get(p, p)} has no '{action}' action")
    st = _state(ctx.tid)
    if action == "send_follow_up" and not st.get("allow_customer_sends"):
        raise OpErr(409, "Sending follow-ups to shoppers through the CRM is OFF. The GM can turn it on; each send would still need a manager's approval.")
    clean = {k: str(v)[:1500] for k, v in (params or {}).items() if k in set(m["writes"][action]["fill"]) | {"lead_ref", "vin", "lead_name", "unit_name"}}
    w = {"id": "w_" + secrets.token_hex(6), "platform": p, "action": action, "label": WRITE_LABEL.get(action, action), "params": clean, "status": "pending_approval",
         "requested_by": ctx.actor, "requested_at": now_iso()}
    def f(s): s.setdefault("writes", []).append(w); s["writes"] = s["writes"][-200:]
    _upd(ctx.tid, f)
    audit(ctx.tid, ctx.actor, p, "write.requested", w["label"], {"write": w["id"]})
    return {"write": w, "note": "Waiting for a manager's approval. Nothing was done inside " + PLATFORMS[p] + " yet."}

def decide_write(ctx, wid, act):
    if ctx.mode != "account" or ctx.role not in MANAGERS: raise PermissionError("A manager approves actions inside vendor systems")
    w = next((x for x in _state(ctx.tid).get("writes", []) if x["id"] == wid), None)
    if not w: raise OpErr(404, "not found")
    if w["status"] != "pending_approval": raise OpErr(409, "Already decided")
    if act == "reject":
        def f(s):
            for x in s.get("writes", []):
                if x["id"] == wid: x.update(status="rejected", decided_by=ctx.actor, decided_at=now_iso())
        _upd(ctx.tid, f); audit(ctx.tid, ctx.actor, w["platform"], "write.rejected", w["label"], {"write": wid})
        return {"ok": True}
    if act != "approve": raise OpErr(404, "not found")
    check_url(w["platform"], ((_state(ctx.tid).get("platforms") or {}).get(w["platform"]) or {}).get("login_url"), for_run=True)
    def f(s):
        for x in s.get("writes", []):
            if x["id"] == wid: x.update(status="approved", approved_by=ctx.actor, approved_at=now_iso())
    _upd(ctx.tid, f); audit(ctx.tid, ctx.actor, w["platform"], "write.approved", w["label"], {"write": wid})
    jid = enqueue(ctx.tid, w["platform"], "write", {"write_id": wid}, ctx.actor)
    return {"ok": True, "job_id": jid, "note": "Approved. Dealer Bot will do it inside " + PLATFORMS[w["platform"]] + " and keep a screenshot of the confirmation."}

def write_shot(ctx, wid):
    w = next((x for x in _state(ctx.tid).get("writes", []) if x["id"] == wid), None)
    if not w or not w.get("shot_path") or not os.path.exists(w["shot_path"]): raise OpErr(404, "no screenshot")
    with open(w["shot_path"], "rb") as f: return {"id": wid, "png_b64": base64.b64encode(f.read()).decode()}

def tick_due():
    """Scheduled READS only (inventory, leads) for platforms that are signed in and have a read cadence."""
    if not os.path.isdir(vault.STATE): return
    for tid in os.listdir(vault.STATE):
        try:
            st = read_json(os.path.join(vault.STATE, tid, "operator.json"), None)
            if not st: continue
            for p, x in (st.get("platforms") or {}).items():
                h = x.get("read_every_hours") or 0
                if not h or x.get("status") != "signed_in" or p not in ADAPTER_PLATFORMS: continue
                lr = (x.get("last_read") or {})
                for kind, what in (("read_inventory", "inventory"), ("read_leads", "leads")):
                    if what == "leads" and p == "vauto": continue
                    at = (lr.get(what) or {}).get("at")
                    if at and (datetime.datetime.now().astimezone() - datetime.datetime.fromisoformat(at)).total_seconds() < h * 3600: continue
                    enqueue(tid, p, kind, {}, "scheduler (read only)")
        except Exception:
            continue

def route(h, method, ctx, p, body_fn):
    g = method == "GET"
    if p == ["operator"] and g: return status(ctx)
    if len(p) == 3 and p[0] == "operator" and not g:
        plat, act = p[1], p[2]
        if plat == "tasks": return submit_code(ctx, act, body_fn().get("code"))
        if plat == "writes":   # /operator/writes/<id>  body {decision}
            return decide_write(ctx, act, str(body_fn().get("decision") or ""))
        if plat == "settings" and act == "customer-sends": return set_customer_sends(ctx, bool(body_fn().get("on")))
        if plat not in PLATFORMS: raise OpErr(404, "unknown platform")
        if act == "credentials": return save_credentials(ctx, plat, body_fn())
        if act == "disconnect": body_fn(); return disconnect(ctx, plat)
        if act == "schedule": return set_schedule(ctx, plat, body_fn().get("hours"))
        if act in ("verify", "read-inventory", "read-leads"):
            body_fn()
            if ctx.mode != "account" or ctx.role not in ("gm", "gsm"): raise PermissionError("Only the GM or GSM can start a sign-in or read")
            jid = enqueue(ctx.tid, plat, {"verify": "verify", "read-inventory": "read_inventory", "read-leads": "read_leads"}[act], {}, ctx.actor)
            return {"ok": True, "job_id": jid, "note": "Started. Status updates on this card."}
        if act == "write": b = body_fn(); return request_write(ctx, plat, str(b.get("action") or ""), b.get("params") or {})
    if len(p) == 4 and p[0] == "operator" and p[1] == "writes" and p[3] == "shot" and g: return write_shot(ctx, p[2])
    return None
