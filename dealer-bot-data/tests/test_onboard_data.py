"""Onboarding: auto brand colors (SSRF-safe website read, palette proposal, preview / edit / accept, preset fallback) and inventory
feed import (CSV / XML, column mapping, VIN validation, error rows, per-tenant storage, read-only, ACTUAL vs DEMO labels).
Isolated temp data dir; no real network (fetches are injected or refused before connecting); nothing is sent."""
import unittest, json, os, sys, time, glob, gzip, socket, importlib.util
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
from harness import Client, engine
os.environ["DEALERBOT_WL_DIR"] = os.path.join(H.TMP, "wl")
os.environ["DEALERBOT_SENDING_ENABLED"] = "0"
from dealerbot import netguard
from dealerbot.wl import api as wl_api, store, workers, brandscan, inventory as inv, safefetch, presets

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SITE = os.path.join(REPO, "dealer-bot-site")
_spec = importlib.util.spec_from_file_location("netguard_real", os.path.join(REPO, "dealer-bot-data", "dealerbot", "netguard.py"))
REAL = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(REAL)     # the harness stubs netguard.validate_url; keep the real one
wl_api.boot(os.path.join(REPO, "seed", "wl"))
HTTPD, BASE = H.start_server()
SAMPLE_CSV = open(os.path.join(SITE, "wl", "samples", "example-motors-demo-feed.csv")).read()

def mk(name):
    c = Client(BASE)
    st, j, _ = c.post("/api/wl/signup", {"dealership_name": name, "rooftop_address": "1 Test St, Testville, TX", "gm_name": "Pat GM", "gm_email": f"gm{time.time_ns()}@t.example",
                                         "password": "correct horse battery", "role": "General Manager", "preset": "chevrolet"})
    assert st == 201, (st, j)
    return c, j["tid"], {"X-DB-Store-Token": j["store_token"]}

PAGE = """<html><head><meta name="theme-color" content="#c8102e"><link rel="stylesheet" href="/css/site.css">
<style>:root{--brand-primary:#C8102E;--brand-primary-dark:#a00d25;--header-bg:#14161a}</style></head>
<body><a href="#abc">x</a><p>&#123456;</p><div style="color:#c8102e">Sale</div></body></html>"""
CSS = ".btn{background:#c8102e;color:#fff}.btn:hover{background:#a00d25}nav{background:#14161a}.muted{color:#777777}body{background:#ffffff}"
def fake_fetch(pages):
    calls = []
    def f(url, **k):
        calls.append(url)
        if url not in pages: raise safefetch.FetchError("HTTP 404")
        v = pages[url]
        if isinstance(v, Exception): raise v
        return url, "text/html; charset=utf-8" if url.endswith("/") else "text/css", v.encode()
    f.calls = calls; return f

class Base(unittest.TestCase):
    def setUp(self): wl_api._rl.clear()

def real_guard():
    """Use the real netguard (DNS + IP checks) inside safefetch and api._url for the duration of a test."""
    def v(u):
        try: return REAL.validate_url(u)
        except REAL.Blocked as e: raise netguard.Blocked(str(e))
    return mock.patch.multiple(netguard, validate_url=v)

class SSRF(Base):
    BAD = ["http://127.0.0.1/", "http://localhost/", "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data/", "http://[::1]/",
           "http://192.168.1.1/", "http://user:pw@example.com/", "http://example.com:8080/", "file:///etc/passwd", "ftp://example.com/x.csv",
           "http://printer.local/", "http://metadata.internal/", "gopher://example.com/"]
    def test_private_and_odd_urls_refused_before_connecting(self):
        with real_guard(), mock.patch.object(socket, "create_connection", side_effect=AssertionError("must not connect")):
            for u in self.BAD:
                with self.assertRaises(safefetch.Blocked, msg=u): safefetch.fetch(u)
    def test_hostname_resolving_to_private_ip_refused(self):
        with real_guard(), mock.patch.object(REAL.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("10.1.2.3", 80))]), \
             mock.patch.object(socket, "create_connection", side_effect=AssertionError("must not connect")):
            with self.assertRaises(safefetch.Blocked): safefetch.fetch("http://dealer-site.example/")
    def test_redirect_to_internal_address_refused(self):
        class Resp:
            status = 302
            def getheader(self, k, d=None): return {"Location": "http://169.254.169.254/latest/"}.get(k, d)
            def read(self, n=-1): return b""
        class Conn:
            def __init__(self, *a, **k): pass
            def request(self, *a, **k): pass
            def getresponse(self): return Resp()
            def close(self): pass
        with real_guard(), mock.patch.object(REAL.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.215.14", 80))]), \
             mock.patch.object(netguard, "_PinnedHTTP", Conn):
            with self.assertRaises(safefetch.Blocked): safefetch.fetch("http://dealer-site.example/")
    def test_gzip_bomb_capped(self):
        bomb = gzip.compress(b"a" * 5_000_000)
        with self.assertRaises(safefetch.FetchError): safefetch._decode(bomb, "gzip", 100_000)
        self.assertEqual(safefetch._decode(gzip.compress(b"ok"), "gzip", 100), b"ok")
    def test_api_rejects_private_url_and_never_fetches(self):
        c, a, ha = mk("Ssrf Motors")
        with real_guard(), mock.patch.object(brandscan.safefetch, "fetch", side_effect=AssertionError("must not fetch")):
            for u in ("http://127.0.0.1/", "http://169.254.169.254/", "http://localhost:8088/"):
                st, j, _ = c.post(f"/api/wl/t/{a}/brand/scan", {"url": u}, headers=ha); self.assertEqual(st, 400, (u, j))
        with real_guard(), mock.patch.object(inv.safefetch, "fetch", side_effect=AssertionError("must not fetch")):
            st, j, _ = c.post(f"/api/wl/t/{a}/inventory/preview", {"feed_url": "http://10.0.0.8/feed.csv"}, headers=ha)
            self.assertEqual(st, 400, j); self.assertIn("not allowed", j["error"])

class Colors(Base):
    def test_extracts_theme_vars_frequency_and_labels_sources(self):
        f = fake_fetch({"https://dealer.example/": PAGE, "https://dealer.example/css/site.css": CSS})
        r = brandscan.scan("https://dealer.example/", "chevrolet", fetch=f)
        self.assertTrue(r["ok"]); self.assertFalse(r["fallback"]); self.assertEqual(r["stylesheets_read"], 1)
        p = r["palette"]
        self.assertEqual(p["accent"]["hex"], "#c8102e"); self.assertEqual(p["accent"]["basis"], "auto-detected")
        self.assertIn("theme-color", p["accent"]["source"])
        self.assertEqual(p["accent_hover"]["hex"], "#a00d25"); self.assertEqual(p["nav"]["hex"], "#14161a")
        self.assertEqual(p["accent_text"]["basis"], "computed"); self.assertEqual(p["accent_text"]["hex"], "#ffffff")
        hexes = [c["hex"] for c in r["candidates"]]
        self.assertNotIn("#abc", hexes); self.assertNotIn("#aabbcc", hexes); self.assertNotIn("#123456", hexes)   # anchors / entities are not colors
        self.assertIn("Auto-detected", r["note"])
    def test_fallback_to_preset_on_failure_or_no_brand_color(self):
        ch = presets.BY_ID["chevrolet"]
        for f in (fake_fetch({}), fake_fetch({"https://grey.example/": "<style>body{color:#222;background:#eeeeee}</style>"})):
            r = brandscan.scan("https://grey.example/", "chevrolet", fetch=f)
            self.assertFalse(r["ok"]); self.assertTrue(r["fallback"]); self.assertTrue(r["reason"])
            self.assertEqual(r["palette"]["accent"]["hex"], ch["accent"]); self.assertEqual(r["palette"]["accent"]["basis"], "preset")
        r = brandscan.scan("https://x.example/", "ford", fetch=lambda *a, **k: (_ for _ in ()).throw(safefetch.Blocked("hostname resolves to a non-public address")))
        self.assertTrue(r["fallback"]); self.assertIn("not allowed", r["reason"]); self.assertEqual(r["palette"]["accent"]["hex"], presets.BY_ID["ford"]["accent"])
    def test_contrast_and_hover_math(self):
        self.assertEqual(brandscan.contrast("#000000", "#ffffff"), 21.0)
        self.assertEqual(brandscan.text_on("#ffd60a")[0], "#111111")
        self.assertNotEqual(brandscan.hover_of("#c8102e"), "#c8102e")
        self.assertEqual(brandscan.norm_hex("rgb(200, 16, 46)"), "#c8102e"); self.assertIsNone(brandscan.norm_hex("rgba(200,16,46,0.2)"))

    def test_scan_preview_edit_accept_flow_per_tenant(self):
        c, a, ha = mk("Color Motors"); _, b, hb = mk("Other Motors")
        f = fake_fetch({"https://dealer.example/": PAGE, "https://dealer.example/css/site.css": CSS})
        with mock.patch.object(brandscan.safefetch, "fetch", f):
            st, j, _ = c.post(f"/api/wl/t/{a}/brand/scan", {"url": "https://dealer.example/"}, headers=ha)
            self.assertEqual(st, 200, j); self.assertTrue(j["scan"]["saved"]); self.assertEqual(j["scan"]["label"], "ACTUAL")
            self.assertEqual(c.post(f"/api/wl/t/{b}/brand/scan", {"url": "https://dealer.example/"}, headers=ha)[0], 404)   # cross-tenant
        self.assertIsNone(store.read(b, "brand_scan.json"))
        self.assertEqual(store.tenant(a)["website_url"], "https://dealer.example/")
        pal = {k: v["hex"] for k, v in j["scan"]["palette"].items()}
        st, j, _ = c.post(f"/api/wl/t/{a}/brand/colors", pal, headers=ha); self.assertEqual(st, 200, j)
        br = j["brand"]; self.assertEqual(br["accent"], "#c8102e"); self.assertEqual(br["accent_hover"], "#a00d25"); self.assertEqual(br["nav"], "#14161a")
        self.assertTrue(br["site_colors"]["auto_detected"]); self.assertFalse(br["site_colors"]["edited"])
        st, j, _ = c.post(f"/api/wl/t/{a}/brand/colors", {**pal, "nav": "#101820"}, headers=ha)
        sc = j["brand"]["site_colors"]; self.assertTrue(sc["edited"])
        self.assertEqual(next(x for x in sc["colors"] if x["key"] == "nav")["basis"], "USER INPUT")
        self.assertEqual(c.get(f"/api/wl/t/{a}/brand")[1]["brand"]["accent_hover"], "#a00d25")         # public page gets the palette
        self.assertEqual(c.post(f"/api/wl/t/{a}/brand/colors", {**pal, "accent": "red"}, headers=ha)[0], 400)
        # picking a preset afterwards replaces the auto accent and marks the auto colors inactive
        st, j, _ = c.post(f"/api/wl/t/{a}/brand", {"preset": "ford"}, headers=ha)
        self.assertEqual(j["brand"]["accent"], presets.BY_ID["ford"]["accent"]); self.assertFalse(j["brand"]["site_colors"]["active"]); self.assertIsNone(j["brand"]["accent_hover"])
        self.assertEqual(store.tenant(b)["brand"].get("accent_hover"), None)
        acts = [x["action"] for x in workers.actions(a)]
        self.assertIn("brand_colors_auto_detected", acts); self.assertIn("brand_colors_accepted", acts)

    def test_demo_store_sample_only_and_never_saved(self):
        c = Client(BASE)
        st, j, _ = c.post("/api/wl/t/example-motors/brand/scan", {"source": "sample"}); self.assertEqual(st, 200, j)
        s = j["scan"]; self.assertTrue(s["ok"]); self.assertFalse(s["saved"]); self.assertEqual(s["label"], "DEMO"); self.assertIn("DEMO", s["page"])
        self.assertEqual(s["palette"]["accent"]["hex"], "#0e7c66")
        self.assertEqual(c.post("/api/wl/t/example-motors/brand/scan", {"url": "https://attacker.example/"})[0], 403)
        self.assertEqual(c.post("/api/wl/t/example-motors/brand/colors", {k: "#0e7c66" for k in ("accent", "accent_hover", "accent_text", "nav")})[0], 403)
        self.assertIsNone(store.read("example-motors", "brand_scan.json"))
        self.assertEqual(c.post(f"/api/wl/t/stevens-creek-chevrolet/brand/scan", {"source": "sample"})[0], 404)

class VIN(unittest.TestCase):
    def test_check_digit(self):
        for v in ("1M8GDM9AXKP042788", "11111111111111111", "1HGCM82633A004352"):
            self.assertIsNone(inv.vin_problem(v), v)
        self.assertIn("check digit", inv.vin_problem("1M8GDM9A1KP042788"))
        self.assertIn("I, O or Q", inv.vin_problem("1M8GDM9AXKP04278O"))
        self.assertIn("17 characters", inv.vin_problem("1M8GDM9AXKP04278"))
        self.assertEqual(inv.vin_problem(""), "VIN is missing")

class Parse(unittest.TestCase):
    def test_mapping_suggestions(self):
        m = inv.suggest(["Stock Number", "VIN", "Model Year", "Make", "Model", "Trim Level", "MSRP", "Internet Price", "Odometer", "Type"])
        self.assertEqual(m, {"vin": "VIN", "stock": "Stock Number", "year": "Model Year", "make": "Make", "model": "Model", "trim": "Trim Level",
                             "price": "Internet Price", "miles": "Odometer", "status": "Type"})
    def test_delimiters(self):
        for d in ("\t", ";", "|"):
            p = inv.parse(d.join(["VIN", "Year", "Make", "Model"]) + "\n" + d.join(["1M8GDM9AXKP042788", "2019", "Chevrolet", "Tahoe"]) + "\n")
            self.assertEqual(p["columns"], ["VIN", "Year", "Make", "Model"]); self.assertEqual(p["rows"][0]["Make"], "Chevrolet")
    def test_xml_feed(self):
        x = """<?xml version="1.0"?><inventory><vehicle id="1"><vin>1M8GDM9AXKP042788</vin><stock>A1</stock><year>2019</year><make>Chevrolet</make>
          <model>Tahoe</model><price><internet>41,995</internet></price><mileage>30120</mileage><type>Used</type></vehicle>
          <vehicle id="2"><vin>11111111111111111</vin><stock>A2</stock><year>2024</year><make>Chevrolet</make><model>Trax</model><mileage>5</mileage><type>New</type></vehicle></inventory>"""
        p = inv.parse(x); self.assertTrue(p["format"].startswith("xml")); self.assertEqual(len(p["rows"]), 2)
        self.assertIn("price/internet", p["columns"])
        m = inv.suggest(p["columns"]); self.assertEqual(m["vin"], "vin"); self.assertEqual(m["miles"], "mileage")
        units, probs, miss = inv.validate(p["rows"], {**m, "price": "price/internet"})
        self.assertEqual(miss, []); self.assertEqual(units[0]["price"], 41995); self.assertEqual(units[0]["condition"], "used")
        with self.assertRaises(inv.IErr): inv.parse('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>')
        with self.assertRaises(inv.IErr): inv.parse("<!doctype html><html><body>hi</body></html>")
    def test_row_validation(self):
        p = inv.parse(SAMPLE_CSV); m = inv.suggest(p["columns"])
        units, probs, miss = inv.validate(p["rows"], m)
        self.assertEqual(len(units), 13); self.assertEqual(len(probs["errors"]), 4)
        msgs = " | ".join(x["message"] for e in probs["errors"] for x in e["problems"])
        for s in ("check digit", "17 characters", "duplicate VIN", "model year"): self.assertIn(s, msgs)
        self.assertTrue(any("not a number" in x["message"] for w in probs["warnings"] for x in w["problems"]))
        self.assertEqual(units[0]["price"], 50620); self.assertEqual(units[0]["miles"], 12400)

class ImportAPI(Base):
    def test_demo_preview_only(self):
        c = Client(BASE)
        st, j, _ = c.post("/api/wl/t/example-motors/inventory/preview", {"text": SAMPLE_CSV, "file_name": "sample.csv"}); self.assertEqual(st, 200, j)
        self.assertEqual(j["label"], "DEMO"); self.assertFalse(j["saved"]); self.assertEqual(j["valid_rows"], 13); self.assertEqual(j["error_rows"], 4)
        self.assertIn("nothing is saved", j["demo_note"])
        self.assertEqual(c.post("/api/wl/t/example-motors/inventory/import", {"text": SAMPLE_CSV, "mapping": j["mapping"]})[0], 403)
        self.assertEqual(c.post("/api/wl/t/example-motors/inventory/preview", {"feed_url": "https://feeds.example/x.csv"})[0], 403)
        self.assertIsNone(store.read("example-motors", "inventory_import.json"))
        self.assertEqual(c.get("/api/wl/t/example-motors/inventory")[1]["label"], "DEMO")

    def test_import_is_per_tenant_read_only_and_labeled_actual(self):
        c, a, ha = mk("Feed Motors"); _, b, hb = mk("Nofeed Motors")
        csvt = "VIN,Stock,Year,Make,Model,Trim,Price,Miles,Status\n1M8GDM9AXKP042788,A1,2019,Chevrolet,Tahoe,LT,\"$41,995\",\"30,120\",Used\n1M8GDM9A1KP042788,A2,2019,Chevrolet,Tahoe,LT,41000,100,Used\n"
        with mock.patch.object(inv.safefetch, "fetch", side_effect=AssertionError("file import must not fetch")):
            st, j, _ = c.post(f"/api/wl/t/{a}/inventory/preview", {"text": csvt, "file_name": "export.csv"}, headers=ha); self.assertEqual(st, 200, j)
            self.assertEqual(j["label"], "ACTUAL"); self.assertEqual((j["valid_rows"], j["error_rows"]), (1, 1))
            self.assertEqual(c.post(f"/api/wl/t/{b}/inventory/import", {"text": csvt, "mapping": j["mapping"]}, headers=ha)[0], 404)   # cross-tenant
            self.assertEqual(c.post(f"/api/wl/t/{a}/inventory/import", {"text": csvt}, headers=ha)[0], 400)                         # mapping must be confirmed
            self.assertEqual(c.post(f"/api/wl/t/{a}/inventory/import", {"text": csvt, "mapping": {**j["mapping"], "vin": "Nope"}}, headers=ha)[0], 400)
            st, j, _ = c.post(f"/api/wl/t/{a}/inventory/import", {"text": csvt, "file_name": "export.csv", "mapping": j["mapping"]}, headers=ha)
        self.assertEqual(st, 200, j); s = j["import"]
        self.assertEqual(s["label"], "ACTUAL"); self.assertTrue(s["read_only"]); self.assertEqual(s["counts"]["imported"], 1); self.assertEqual(s["counts"]["errors"], 1)
        self.assertEqual(s["units"][0]["price"], 41995)
        self.assertTrue(os.path.isfile(os.path.join(store.tdir(a), "inventory_import.json")))
        self.assertFalse(os.path.exists(os.path.join(store.tdir(b), "inventory_import.json")))
        self.assertIsNone(c.get(f"/api/wl/t/{b}/inventory", headers=hb)[1]["import"])
        cnt = {x["key"]: x for x in c.get(f"/api/wl/t/{a}/dashboard", headers=ha)[1]["counts"]}
        self.assertEqual(cnt["imported_units"]["value"], 1); self.assertEqual(cnt["imported_units"]["tag"], "ACTUAL")
        self.assertFalse(os.path.exists(os.path.join(engine.TENANTS, a, "inventory.json")))     # never touches the live/engine inventory
        self.assertIn("never changes live prices", s["note"])

    def test_missing_required_mapping_and_limits(self):
        c, a, ha = mk("Map Motors")
        st, j, _ = c.post(f"/api/wl/t/{a}/inventory/preview", {"text": "Serial,Yr,Maker,Line\nX,2020,Chevrolet,Trax\n"}, headers=ha)
        self.assertEqual(st, 200, j); self.assertIn("vin", j["missing_required"]); self.assertEqual(j["valid_rows"], 0)
        st, j, _ = c.post(f"/api/wl/t/{a}/inventory/preview", {"text": "Serial,Yr,Maker,Line\n1M8GDM9AXKP042788,2020,Chevrolet,Trax\n",
                                                              "mapping": {"vin": "Serial", "year": "Yr", "make": "Maker", "model": "Line"}}, headers=ha)
        self.assertEqual(j["valid_rows"], 1)
        self.assertEqual(c.post(f"/api/wl/t/{a}/inventory/preview", {"text": "VIN,Year,Make,Model\n", "mapping": {"vin": "VIN", "year": "VIN", "make": "Make", "model": "Model"}}, headers=ha)[0], 400)
        import http.client, urllib.parse
        u = urllib.parse.urlsplit(BASE); hc = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
        hc.putrequest("POST", f"/api/wl/t/{a}/inventory/preview"); hc.putheader("Content-Type", "application/json"); hc.putheader("Origin", BASE)
        hc.putheader("X-DB-Store-Token", ha["X-DB-Store-Token"]); hc.putheader("Content-Length", str(wl_api.MAX_FEED_JSON + 1)); hc.endheaders()
        self.assertEqual(hc.getresponse().status, 413); hc.close()

    def test_feed_url_via_safe_fetch(self):
        c, a, ha = mk("Url Motors")
        feed = "VIN,Year,Make,Model,Price\n1M8GDM9AXKP042788,2019,Chevrolet,Tahoe,40000\n"
        f = mock.Mock(return_value=("https://feeds.example/inv.csv", "text/csv", feed.encode()))
        with mock.patch.object(inv.safefetch, "fetch", f):
            st, j, _ = c.post(f"/api/wl/t/{a}/inventory/preview", {"feed_url": "https://feeds.example/inv.csv"}, headers=ha); self.assertEqual(st, 200, j)
            st, j, _ = c.post(f"/api/wl/t/{a}/inventory/import", {"feed_url": "https://feeds.example/inv.csv", "mapping": j["mapping"]}, headers=ha)
        self.assertEqual(st, 200, j); self.assertEqual(j["import"]["source"]["kind"], "feed_url")
        self.assertEqual(store.tenant(a)["inventory_feed_url"], "https://feeds.example/inv.csv")
        self.assertEqual(f.call_args.kwargs["max_bytes"], inv.MAX_FEED)

class Onboarding(Base):
    def test_steps_and_static_copy(self):
        self.assertEqual(wl_api.STEPS[:4], ["signup", "brand", "inventory", "vinsolutions"])
        txt = ""
        for p in ("signup/signup.js", "wl/colors.js", "wl/inventory.js", "wl/tenant.js", "wl/samples/example-motors-demo-feed.csv"):
            with open(os.path.join(SITE, p)) as fh: txt += fh.read()
        with open(brandscan.SAMPLE) as fh: txt += fh.read()
        for bad in ("Tide Merge", "Stevens", "partner of", "certified by", "official partner", "integrated with Cox", "[LINK]", "lorem"):
            self.assertNotIn(bad.lower(), txt.lower(), bad)
        self.assertIn("Auto-detected", open(os.path.join(SITE, "wl", "colors.js")).read())
        with open(brandscan.SAMPLE) as fh: self.assertIn("DEMO", fh.read())

if __name__ == "__main__": unittest.main()
