#!/usr/bin/env python3
"""Dealer Bot static + API server (stdlib only). Serves /workspace/dealer-bot-site exactly like
`python3 -m http.server`, plus the JSON API documented in /workspace/dealer-bot-data/API.md."""
import os, sys, json, re, time, threading, queue, secrets, hashlib, collections, http.server, urllib.parse, traceback, functools, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dealerbot import envboot  # noqa: F401  (must run before other dealerbot imports: maps DEALERBOT_DATA_DIR / PORT to every path)
from dealerbot import engine
from dealerbot.netguard import validate_url, Blocked
from dealerbot.adapters import now_iso

SITE = os.environ.get("DEALERBOT_SITE", "/workspace/dealer-bot-site")
PORT = int(os.environ.get("DEALERBOT_PORT", "8088"))      # envboot maps the platform's $PORT here
# Bind: DEALERBOT_BIND, then HOST; on a platform that sets $PORT (Render) default to 0.0.0.0; locally stay on 127.0.0.1.
BIND = os.environ.get("DEALERBOT_BIND") or os.environ.get("HOST") or ("0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
from dealerbot import jobsvc
from dealerbot import api2, service as platform_service, config as pconfig, db as pdb, security as psecurity
from dealerbot.logs import log as slog
try:    # competitor-pricing API (additive module: dealerbot/pricing/); if it fails to import, the rest of the server is unaffected
    from dealerbot.pricing import api as pricing_api
except Exception as _e:
    pricing_api = None
    slog("pricing_api_unavailable", error=repr(_e)[:200])
try:    # Profit Engine API (/api/engine/, /api/v1/demo-requests) and CRM integration (/api/vin/): additive; failures never affect the rest of the server
    from dealerbot.profit import api as engine_api
except Exception as _e:
    engine_api = None
    slog("engine_api_unavailable", error=repr(_e)[:200])
try:
    from dealerbot.integrations.vinsolutions import api as vin_api
except Exception as _e:
    vin_api = None
    slog("vin_api_unavailable", error=repr(_e)[:200])
try:    # White-label multi-tenant platform (/s/<tenant>/, /signup/, /api/wl/*)
    from dealerbot.wl import api as wl_api, store as wl_store, usage as wl_usage, auth as wl_auth
except Exception as _e:
    wl_api = None
    slog("wl_api_unavailable", error=repr(_e)[:200])
WL_PAGE_RE = re.compile(r"^/s/([a-z0-9][a-z0-9-]{2,47})(/?)$")
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:    # Connect-your-store / credential vault / plan API (additive)
    from dealerbot.dbx import api as dbx_api
except Exception as _e:
    dbx_api = None
    slog("dbx_api_unavailable", error=repr(_e)[:200])
import gzip as _gzip
_GZ_CACHE = {}
_GZ_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml", ".md": "text/markdown; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".mjs": "text/javascript; charset=utf-8"}
JOBS_DIR = jobsvc.JOBS_DIR
MAX_BODY = 16 * 1024
TENANTS_PER_IP_PER_HOUR = 3
TENANTS_GLOBAL_PER_HOUR = 30
MAX_COMPETITORS = 5
JOB_RE = jobsvc.JOB_RE
TEXT_RE = re.compile(r"^[\w .,&'()/+-]{1,120}$", re.U)
BRAND_RE = re.compile(r"^[\w .&'-]{1,40}$", re.U)
job_q = jobsvc.job_q
rate_lock = threading.Lock()
job_path, save_job, load_job = jobsvc.job_path, jobsvc.save_job, jobsvc.load_job

def log(msg):
    print(f"{now_iso()} {msg}", flush=True)

def public_tenant_view(cfg, include_status=True):
    d = engine.tenant_dir(cfg["id"])
    st = engine.read_json(os.path.join(d, "status.json"), {}) or {}
    v = {k: cfg.get(k) for k in ("id", "store_name", "website_url", "brands", "platform", "created_at")}
    v["competitors"] = [{k: c.get(k) for k in ("id", "name", "website_url", "brands", "platform")} for c in cfg.get("competitors", [])]
    if include_status:
        stores = {}
        for sid, r in (st.get("stores") or {}).items():
            stores[sid] = {"status": r.get("status"), "platform": r.get("platform"), "counts": r.get("counts"),
                           "changes": r.get("changes"), "captured_at": r.get("captured_at"), "errors": (r.get("errors") or [])[:10]}
        v["status"] = {"status": st.get("status") or "never_synced", "last_run_started": st.get("last_run_started"),
                       "last_run_finished": st.get("last_run_finished"), "matched_models": st.get("matched_models"),
                       "priced_pairs": st.get("priced_pairs"), "stores": stores}
        if cfg.get("last_job_id"):
            v["status"]["last_job_id"] = cfg["last_job_id"]
    return v

class Handler(http.server.SimpleHTTPRequestHandler):
    timeout = 30
    server_version = "DealerBot/1.0"

    def log_request(self, code="-", size="-"):
        super().log_request(code, size)
        if wl_api:
            try:
                raw = getattr(self, "_wl_orig", None) or self.path
                tid, _k = wl_usage.tenant_of(raw, self.headers.get("Host"))
                wl_usage.record(raw, self.command, getattr(code, "value", code), self.headers.get("Host"), self.client_ip(),
                                wl_auth.auth_kind(self, tid) if tid else "none")
            except Exception:
                pass

    def _wl_route(self, method):
        """White-label routes. Returns True if handled. /s/<tenant>/ and mapped custom hosts serve the tenant page."""
        if not wl_api:
            return False
        self._wl_orig = self.path
        u = urllib.parse.urlsplit(self.path)
        if u.path.startswith("/api/wl/"):
            return wl_api.handle(self, method, u.path, urllib.parse.parse_qs(u.query))
        if method != "GET":
            return False
        m = WL_PAGE_RE.match(u.path)
        if m:
            if not m.group(2):
                self.send_response(301); self.send_header("Location", u.path + "/" + (("?" + u.query) if u.query else "")); self.send_header("Content-Length", "0"); self.end_headers()
                return True
            self.path = "/wl/tenant.html"
            return False
        if u.path in ("/", "/index.html") and wl_store.tenant_for_host(self.headers.get("Host")):
            self.path = "/wl/tenant.html"
        if u.path in ("/signup", "/start"):
            self.send_response(301); self.send_header("Location", "/signup/"); self.send_header("Content-Length", "0"); self.end_headers()
            return True
        return False

    def log_message(self, fmt, *args):
        sys.stdout.write("%s %s - %s\n" % (now_iso(), self.client_ip(), fmt % args)); sys.stdout.flush()

    def client_ip(self):
        ip = self.client_address[0]
        if ip in ("127.0.0.1", "::1"):
            h = self.headers.get("CF-Connecting-IP") or (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            if h:
                return h[:64]
        return ip

    # ---------- helpers
    def send_json(self, code, obj):
        body = json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in getattr(self, "_extra_headers", []):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def err(self, code, msg):
        self.send_json(code, {"error": msg})

    # ---------- routing
    def end_headers(self):
        # security headers for every response (static + API)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if self.path.startswith(("/wl/", "/signup")):
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self' 'sha256-uap6C9ggrWEsU2MCeLgdKP9RhBsUmkkWJqPamXosMQI='; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.send_header("Referrer-Policy", "no-referrer")
        if self.path.startswith("/app/live"):
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        super().end_headers()

    def _vin(self, method):
        u = urllib.parse.urlsplit(self.path)
        if not vin_api or not u.path.startswith("/api/vin/"):
            return False
        body = b""
        if method == "POST":
            try: n = int(self.headers.get("Content-Length") or 0)
            except ValueError: n = 0
            if n > vin_api.MAX_UPLOAD + 1000:
                self.err(413, "too large"); return True
            body = self.rfile.read(n)
        try:
            code, hdrs, raw = vin_api.handle(method, u.path, urllib.parse.parse_qs(u.query), self.headers, body)
        except Exception:
            log("vin api error " + traceback.format_exc()); self.err(500, "internal error"); return True
        self.send_response(code)
        for k, v in hdrs.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)
        return True

    def _static_gzip(self, path):
        """gzip text assets (cached by mtime). Returns True if served."""
        if "gzip" not in (self.headers.get("Accept-Encoding") or ""):
            return False
        ext = os.path.splitext(path)[1].lower()
        if ext not in _GZ_TYPES or ".." in path:
            return False
        fs = os.path.realpath(os.path.join(SITE, urllib.parse.unquote(path).lstrip("/")))
        if not fs.startswith(os.path.realpath(SITE) + os.sep) or not os.path.isfile(fs):
            return False
        st = os.stat(fs)
        if st.st_size < 1400 or st.st_size > 8_000_000:
            return False
        key = (fs, st.st_mtime_ns, st.st_size)
        raw = _GZ_CACHE.get(key)
        if raw is None:
            with open(fs, "rb") as f:
                raw = _gzip.compress(f.read(), 6)
            if len(_GZ_CACHE) > 300: _GZ_CACHE.clear()
            _GZ_CACHE[key] = raw
        self.send_response(200)
        self.send_header("Content-Type", _GZ_TYPES[ext])
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Last-Modified", self.date_time_string(st.st_mtime))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)
        return True

    def do_GET(self):
        if self._wl_route("GET"):
            return
        path = urllib.parse.urlsplit(self.path).path
        if dbx_api and path.startswith("/api/dbx/") and dbx_api.handle(self, "GET", path, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)):
            return
        if engine_api and (path.startswith("/api/engine/")) and engine_api.handle(self, "GET", path, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)):
            return
        if self._vin("GET"):
            return
        if pricing_api and path.startswith("/api/pricing/") and pricing_api.handle(self, "GET", path, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)):
            return
        if path.startswith("/api/v2/"):
            return api2.dispatch(self, "GET", path)
        if path == "/api" or path.startswith("/api/"):
            try:
                return self.api_get(path)
            except Exception:
                log("GET error " + traceback.format_exc())
                return self.err(500, "internal error")
        if not path.startswith("/api") and self._static_gzip(path if not path.endswith("/") else path + "index.html"):
            return
        return super().do_GET()

    def do_HEAD(self):
        path = urllib.parse.urlsplit(self.path).path
        if path.startswith("/api/"):
            return self.do_GET()
        return super().do_HEAD()

    def do_POST(self):
        if self._wl_route("POST"):
            return
        path = urllib.parse.urlsplit(self.path).path
        if dbx_api and path.startswith("/api/dbx/") and dbx_api.handle(self, "POST", path, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)):
            return
        if engine_api and (path.startswith("/api/engine/") or path == "/api/v1/demo-requests") and engine_api.handle(self, "POST", path, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)):
            return
        if self._vin("POST"):
            return
        if pricing_api and path.startswith("/api/pricing/") and pricing_api.handle(self, "POST", path, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)):
            return
        if path.startswith("/api/v2/"):
            return api2.dispatch(self, "POST", path)
        try:
            if path == "/api/tenants":
                return self.create_tenant()
            return self.err(404, "not found")
        except Exception:
            log("POST error " + traceback.format_exc())
            return self.err(500, "internal error")

    def do_PUT(self):
        p = urllib.parse.urlsplit(self.path).path
        if p.startswith("/api/v2/"):
            return api2.dispatch(self, self.command, p)
        self.err(405, "method not allowed")
    do_DELETE = do_PATCH = do_PUT

    def do_OPTIONS(self):
        self.send_response(204); self.send_header("Allow", "GET, HEAD, POST, OPTIONS"); self.end_headers()

    def api_get(self, path):
        parts = [p for p in path.split("/") if p][1:]  # drop 'api'
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        if parts == ["health"]:
            return self.send_json(200, {"ok": True, "time": now_iso(), "queue": job_q.qsize()})
        if parts == ["tenants"]:
            return self.send_json(200, {"tenants": [public_tenant_view(c) for c in engine.list_tenants() if c.get("public")]})
        if len(parts) == 2 and parts[0] == "jobs":
            if not JOB_RE.match(parts[1]):
                return self.err(404, "job not found")
            j = load_job(parts[1])
            if not j:
                return self.err(404, "job not found")
            return self.send_json(200, {k: j.get(k) for k in ("job_id", "tenant_id", "status", "progress", "counts", "message",
                                                                "created_at", "started_at", "finished_at")})
        if len(parts) >= 2 and parts[0] == "tenants":
            tid = parts[1]
            if not engine.ID_RE.match(tid):
                return self.err(404, "tenant not found")
            cfg = engine.load_config(tid)
            if not cfg or cfg.get("private") or cfg.get("hidden_from_public_listing"):
                return self.err(404, "tenant not found")     # platform (signed-up) tenants are only reachable through /api/v2 with a session
            d = engine.tenant_dir(tid)
            if len(parts) == 2:
                return self.send_json(200, public_tenant_view(cfg))
            if len(parts) == 3 and parts[2] == "inventory":
                return self.send_store(os.path.join(d, "inventory.json"), q)
            if len(parts) == 3 and parts[2] == "matches":
                m = engine.read_json(os.path.join(d, "matches.json"))
                return self.send_json(200, m) if m else self.err(404, "no matches yet (sync not finished)")
            if len(parts) == 3 and parts[2] == "competitors":
                return self.send_json(200, {"competitors": public_tenant_view(cfg, False)["competitors"]})
            if len(parts) == 4 and parts[2] == "competitors":
                cid = parts[3]
                if cid not in {c["id"] for c in cfg.get("competitors", [])}:
                    return self.err(404, "competitor not found")
                return self.send_store(os.path.join(d, "competitors", cid + ".json"), q)
        return self.err(404, "not found")

    def send_store(self, path, q):
        doc = engine.read_json(path)
        if not doc:
            return self.err(404, "no data yet (sync not finished)")
        cond = (q.get("condition") or [None])[0]
        if cond in ("new", "used"):
            doc = dict(doc); doc["units"] = [u for u in doc.get("units", []) if u.get("condition") == cond]
        for u in doc.get("units", []):
            u.pop("fingerprint", None)
        return self.send_json(200, doc)

    # ---------- POST /api/tenants
    def create_tenant(self):
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            return self.err(415, "Content-Type must be application/json")
        try:
            n = int(self.headers.get("Content-Length") or "-1")
        except ValueError:
            n = -1
        if n < 0:
            return self.err(411, "Content-Length required")
        if n > MAX_BODY:
            return self.err(413, f"body too large (max {MAX_BODY} bytes)")
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self.err(400, "invalid JSON")
        if not isinstance(body, dict):
            return self.err(400, "JSON object expected")
        errs = []
        name = body.get("store_name")
        if not isinstance(name, str) or not TEXT_RE.match(name.strip()):
            errs.append("store_name: 1-120 chars of letters, numbers, spaces and basic punctuation")
        url = body.get("website_url")
        brands = body.get("brands", [])
        if not isinstance(brands, list) or len(brands) > 10 or not all(isinstance(b, str) and BRAND_RE.match(b.strip()) for b in brands):
            errs.append("brands: list of up to 10 short strings")
        comps = body.get("competitors", [])
        if not isinstance(comps, list) or len(comps) > MAX_COMPETITORS:
            errs.append(f"competitors: list of up to {MAX_COMPETITORS}")
            comps = []
        clean_comps = []
        urls = [("website_url", url)]
        for i, c in enumerate(comps):
            if not isinstance(c, dict):
                errs.append(f"competitors[{i}]: object expected"); continue
            cn = c.get("name")
            if not isinstance(cn, str) or not TEXT_RE.match(cn.strip()):
                errs.append(f"competitors[{i}].name invalid")
            cb = c.get("brands", brands)
            if not isinstance(cb, list) or len(cb) > 10 or not all(isinstance(b, str) and BRAND_RE.match(b.strip()) for b in cb):
                errs.append(f"competitors[{i}].brands invalid"); cb = []
            urls.append((f"competitors[{i}].website_url", c.get("website_url")))
            clean_comps.append({"name": (cn or "").strip(), "website_url": c.get("website_url"), "brands": [b.strip() for b in cb]})
        for field, u in urls:
            try:
                validate_url(u)
            except Blocked as e:
                errs.append(f"{field}: {e}")
        extra = set(body) - {"store_name", "website_url", "brands", "competitors"}
        if extra:
            errs.append("unknown fields: " + ", ".join(sorted(extra))[:200])
        if errs:
            return self.send_json(400, {"error": "validation failed", "details": errs})
        ip = self.client_ip()
        iph = hashlib.sha256(ip.encode()).hexdigest()[:16]
        with rate_lock:
            # persistent rate limit: count tenants created in the last hour (survives restarts)
            cutoff = datetime.datetime.now().astimezone() - datetime.timedelta(hours=1)
            recent = []
            for c in engine.list_tenants():
                try:
                    if c.get("created_by_ip_hash") and datetime.datetime.fromisoformat(c["created_at"]) > cutoff:
                        recent.append(c["created_by_ip_hash"])
                except (KeyError, ValueError):
                    pass
            if recent.count(iph) >= TENANTS_PER_IP_PER_HOUR:
                return self.err(429, f"rate limit: max {TENANTS_PER_IP_PER_HOUR} new tenants per hour per IP")
            if len(recent) >= TENANTS_GLOBAL_PER_HOUR:
                return self.err(429, "rate limit: too many new tenants right now, try later")
            if job_q.full():
                return self.err(503, "sync queue is full, try again later")
            cfg = engine.create_tenant(name.strip(), url, [b.strip() for b in brands], clean_comps, created_by=ip)
        jid = "j_" + secrets.token_hex(12)
        job = {"job_id": jid, "tenant_id": cfg["id"], "status": "queued", "created_at": now_iso(),
               "progress": {"stores_total": 1 + len(clean_comps), "stores_done": 0, "detail": []},
               "counts": {}, "message": "queued"}
        save_job(job)
        cfg["last_job_id"] = jid
        engine.atomic_write(os.path.join(engine.tenant_dir(cfg["id"]), "config.json"), cfg)
        try:
            job_q.put_nowait(jid)
        except queue.Full:
            job.update(status="error", message="queue full"); save_job(job)
            return self.err(503, "sync queue is full, try again later")
        log(f"tenant {cfg['id']} created by {hashlib.sha256(ip.encode()).hexdigest()[:10]} job {jid}")
        return self.send_json(202, {"id": cfg["id"], "job_id": jid, "status_url": f"/api/jobs/{jid}", "tenant_url": f"/api/tenants/{cfg['id']}"})

class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

def scheduler():
    """Every 30 s: deliver approved messages whose send window opened, draft due follow-ups; hourly: re-sync live tenants."""
    last_sync_check = 0
    while True:
        try:
            platform_service.run_due()
            try:
                from dealerbot.bdc import automation as _ba, cadence as _bc
                _ba.process_due()       # queued / retrying automation events (never sends)
                _bc.tick()              # 24/7 cadence drafting into the approval queue, At Risk / Reactivation flags
            except Exception:
                slog("bdc_tick_error", trace=traceback.format_exc()[-600:])
            api2.SCHED["last"] = now_iso()
            if time.time() - last_sync_check > 600:
                last_sync_check = time.time()
                platform_service.resync_due()
                try:
                    from dealerbot.opmode import core as _op
                    _op.tick_due()          # scheduled READS only; writes always wait for a manager
                except Exception:
                    slog("operator_tick_error", trace=traceback.format_exc()[-400:])
                try:
                    from dealerbot.dbx import connectors as _cn
                    _cn.feed_resync_due()
                except Exception:
                    slog("feed_resync_error", trace=traceback.format_exc()[-400:])
        except Exception:
            slog("scheduler_error", trace=traceback.format_exc()[-800:])
        time.sleep(30)

def main():
    pdb.connect()
    jobsvc.start_workers()
    if wl_api:
        try:
            added = wl_api.boot(os.environ.get("DEALERBOT_WL_SEED") or os.path.join(REPO_ROOT, "seed", "wl"))
            slog("wl_boot", seeded=added)
        except Exception:
            slog("wl_boot_error", trace=traceback.format_exc()[-600:])
    if os.environ.get("DEALERBOT_SCHEDULER", "1") != "0":
        threading.Thread(target=scheduler, daemon=True).start()
        def _seed_demo():
            try:
                from dealerbot.bdc import dashboard as _bd
                _bd.ensure_demo()
            except Exception:
                slog("bdc_demo_seed_error", trace=traceback.format_exc()[-600:])
        threading.Thread(target=_seed_demo, daemon=True).start()
    handler = functools.partial(Handler, directory=SITE)
    httpd = Server((BIND, PORT), handler)
    slog("server_start", bind=BIND, port=PORT, site=SITE, db=pconfig.DB_PATH)
    log(f"Dealer Bot server on http://{BIND}:{PORT} serving {SITE}")
    httpd.serve_forever()

if __name__ == "__main__":
    main()
