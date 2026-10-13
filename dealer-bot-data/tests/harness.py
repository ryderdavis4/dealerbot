"""Test harness: isolated temp data dir, in-process server on a free port, tiny cookie-aware HTTP client. No real network, no real sends."""
import os, sys, json, tempfile, threading, functools, urllib.request, urllib.error, http.cookiejar, socket, shutil, time

TMP = tempfile.mkdtemp(prefix="dealerbot-test-")
os.environ.update(DEALERBOT_DATA_DIR=TMP, DEALERBOT_DB=os.path.join(TMP, "test.db"), DEALERBOT_TENANTS_DIR=os.path.join(TMP, "tenants"),
                  DEALERBOT_JOBS_DIR=os.path.join(TMP, "jobs"), DEALERBOT_SYNC_DISABLED="1", DEALERBOT_EMAIL_PROVIDER="fake", DEALERBOT_SMS_PROVIDER="fake",
                  DEALERBOT_SCHEDULER="0", DEALERBOT_STICKERS="0", DEALERBOT_STICKER_CACHE=os.path.join(TMP, "stickers"))
for k in list(os.environ):
    if k.startswith(("DEALERBOT_SMTP", "DEALERBOT_RESEND", "DEALERBOT_SENDGRID", "DEALERBOT_TWILIO", "DEALERBOT_LLM")):
        del os.environ[k]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dealerbot import config, db, engine, netguard, server, service, security, inventory, providers, timeutil  # noqa

netguard.validate_url = lambda u, *a, **k: u   # tests never resolve DNS / touch the network
import http.server

def start_server(site=None):
    handler = functools.partial(server.Handler, directory=site or os.path.join(TMP, "site"))
    os.makedirs(os.path.join(TMP, "site"), exist_ok=True)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    httpd = server.Server(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{port}"

class Client:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = None
    def cookie(self, name="dbsid"):
        for c in self.jar:
            if c.name == name: return c
    def req(self, method, path, body=None, headers=None, raw=None, ctype="application/json", csrf=True, origin=True):
        h = {}
        data = None
        if raw is not None:
            data = raw if isinstance(raw, bytes) else raw.encode()
            h["Content-Type"] = ctype
        elif body is not None or method == "POST":
            data = json.dumps(body or {}).encode(); h["Content-Type"] = "application/json"
        if method != "GET":
            if origin: h["Origin"] = self.base
            if csrf and self.csrf: h["X-CSRF-Token"] = self.csrf
        h.update(headers or {})
        r = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        try:
            with self.op.open(r, timeout=20) as resp:
                txt = resp.read().decode()
                return resp.status, (json.loads(txt) if txt and resp.headers.get("Content-Type", "").startswith("application/json") else txt), resp.headers
        except urllib.error.HTTPError as e:
            txt = e.read().decode()
            try: return e.code, json.loads(txt), e.headers
            except ValueError: return e.code, txt, e.headers
    def get(self, path, **k): return self.req("GET", path, **k)
    def post(self, path, body=None, **k): return self.req("POST", path, body, **k)
    def signup(self, email, store="Test Motors", password="correct horse battery", **extra):
        body = {"email": email, "name": "Pat Manager", "password": password, "store_name": store, "website_url": "https://www.testmotors.example",
                "brands": ["Chevrolet"], "competitors": [{"name": "Rival Chevrolet", "website_url": "https://www.rival.example"}]}
        body.update(extra)
        st, j, h = self.post("/api/v2/auth/signup", body)
        if st == 201: self.csrf = j["csrf"]
        return st, j, h
    def login(self, email, password="correct horse battery"):
        st, j, h = self.post("/api/v2/auth/login", {"email": email, "password": password})
        if st == 200: self.csrf = j["csrf"]
        return st, j, h

def write_inventory(tid, units, captured="2026-09-29T12:00:00-05:00"):
    """Fixture inventory (TEST DATA ONLY, written into the temp dir)."""
    d = engine.tenant_dir(tid); os.makedirs(os.path.join(d, "competitors"), exist_ok=True)
    engine.atomic_write(os.path.join(d, "inventory.json"), {"store": {"name": "Test Motors", "website_url": "https://www.testmotors.example/", "platform": "dealeron"},
                        "captured_at": captured, "status": "ok", "stale": False, "counts": {"total": len(units), "new": len(units), "used": 0, "with_price": len(units)}, "units": units})

def unit(vin="1TESTVIN0000000001", stock="T100", model="Trax", trim="LT", price=22019.0, status="In Stock", year=2026, cond="new"):
    return {"vin": vin, "stock_number": stock, "condition": cond, "year": year, "make": "Chevrolet", "model": model, "trim": trim, "name": f"{year} Chevrolet {model} {trim}",
            "exterior_color": "Apex Red", "msrp": price + 1500, "advertised_price_with_fees": price, "advertised_headline_price": price, "advertised_headline_label": "Net Purchase Price",
            "status": status, "call_for_price": False, "detail_url": f"https://www.testmotors.example/{vin}", "captured_at": "2026-09-29T12:00:00-05:00",
            "sticker": {"ok": True, "title": f"{year} {model.upper()} {trim.upper()}", "engine": "1.2L TURBO", "transmission": "AUTOMATIC", "exterior": "APEX RED", "rpo": [],
                        "base_msrp": price + 905, "total_options": 595.0, "lines": [{"text": "LT CONVENIENCE PACKAGE", "price": 595.0, "kind": "option", "includes": []}]}}

def _phone(email):
    import hashlib
    d = int(hashlib.sha1(email.encode()).hexdigest(), 16) % 10000000
    return "415%07d" % d

def adf(first="Casey", last="Shopper", email="casey@example.com", phone=None, model="Trax", stock="T100", comments="Is it available?", src="CarGurus"):
    phone = phone or _phone(email)
    return f'''<?xml version="1.0"?><?adf version="1.0"?><adf><prospect><requestdate>2026-09-29T10:00:00-07:00</requestdate>
<vehicle interest="buy" status="new"><year>2026</year><make>Chevrolet</make><model>{model}</model><trim>LT</trim><stock>{stock}</stock></vehicle>
<customer><contact><name part="first">{first}</name><name part="last">{last}</name><email>{email}</email><phone>{phone}</phone></contact><comments>{comments}</comments></customer>
<vendor><vendorname>Test Motors</vendorname></vendor><provider><name>{src}</name></provider></prospect></adf>'''
