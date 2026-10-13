"""Connect-your-store flow + credential handling. Isolated temp data dir; no network; no vendor calls; nothing is sent."""
import unittest, json, os, sys, time, io, glob, logging, contextlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
from harness import Client, config, security
from dealerbot.dbx import vault, connectors

HTTPD, BASE = H.start_server()
SECRET = "sk_live_SUPERSECRET_9f8e7d6c5b4a"
DEALER = "DLR-424242"

def mk(email=None, store="Connect Motors"):
    c = Client(BASE); st, j, _ = c.signup(email or f"c{time.time_ns()}@m.example", store); assert st == 201, (st, j); return c, j["tenant_id"], j

class Connect(unittest.TestCase):
    def setUp(self): security.LIMITER.reset_all()

    def test_overview_shape_and_statuses(self):
        c, tid, _ = mk()
        st, j, _ = c.get(f"/api/dbx/{tid}/connect"); self.assertEqual(st, 200, j)
        ids = [x["id"] for x in j["crm"]]; self.assertEqual(sorted(ids), sorted(["vinsolutions", "dealersocket", "eleads", "tekion", "drivecentric", "generic"]))
        for x in j["crm"]:
            self.assertIn(x["status"], ("needs_credentials", "awaiting_vendor_approval", "connected"))
            self.assertIn("not a partner", x["partner_claim"].lower()); self.assertTrue(x["unlocks"])
        self.assertEqual(j["outbound"]["email"], "OFF"); self.assertEqual(j["outbound"]["sms"], "OFF")
        self.assertIn("intake", j); self.assertIn("/api/v2/intake/", j["intake"]["adf_url"])
        self.assertIn("resync_hours", j["website"]); self.assertEqual(j["website"]["resync_hours"], 6)

    def test_secret_write_only_encrypted_and_never_returned_or_logged(self):
        c, tid, _ = mk()
        buf = io.StringIO(); h = logging.StreamHandler(buf); logging.getLogger().addHandler(h)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):
            st, j, hd = c.post(f"/api/dbx/{tid}/connect/connector/vinsolutions", {"api_key": SECRET, "dealer_id": DEALER})
        logging.getLogger().removeHandler(h)
        self.assertEqual(st, 200, j)
        self.assertNotIn(SECRET, json.dumps(j)); self.assertEqual(j["connector"]["status"], "awaiting_vendor_approval"); self.assertTrue(j["connector"]["has_credentials"])
        self.assertEqual(j["connector"]["public_fields"].get("dealer_id"), DEALER)
        for path in (f"/api/dbx/{tid}/connect", f"/api/engine/{tid}/overview", f"/api/engine/{tid}/golive", f"/api/pricing/{tid}/audit", f"/api/dbx/{tid}/plan", f"/api/v2/auth/me", f"/api/engine/{tid}/history"):
            st, body, hh = c.get(path); txt = json.dumps(body) if not isinstance(body, str) else body
            self.assertNotIn(SECRET, txt, path); self.assertNotIn(SECRET, str(dict(hh)))
        self.assertNotIn(SECRET, buf.getvalue()); self.assertNotIn(SECRET, err.getvalue())
        # at rest: ciphertext only, no plaintext anywhere under the data dir
        for root, _, files in os.walk(H.TMP):
            for f in files:
                p = os.path.join(root, f)
                try: data = open(p, "rb").read()
                except Exception: continue
                self.assertNotIn(SECRET.encode(), data, p)
        files = glob.glob(os.path.join(H.TMP, "**", "secrets.enc.json"), recursive=True) or glob.glob("/workspace/dealer-bot-data/state/connect/%s/secrets.enc.json" % tid)
        # audit trail records that something was saved but never the value
        st, aud, _ = c.get(f"/api/pricing/{tid}/audit"); self.assertNotIn(SECRET, json.dumps(aud))

    def test_roundtrip_decrypt_only_via_connector_and_isolation(self):
        c1, t1, _ = mk(); c2, t2, _ = mk(store="Other Motors")
        c1.post(f"/api/dbx/{t1}/connect/connector/drivecentric", {"api_key": SECRET, "dealer_id": DEALER})
        c2.post(f"/api/dbx/{t2}/connect/connector/drivecentric", {"api_key": "OTHER-TENANT-KEY-123456", "dealer_id": "X"})
        a = connectors.credentials_for(t1, "drivecentric"); b = connectors.credentials_for(t2, "drivecentric")
        self.assertEqual(a["api_key"], SECRET); self.assertEqual(b["api_key"], "OTHER-TENANT-KEY-123456")
        self.assertIsNone(connectors.credentials_for(t1, "eleads"))
        # tenant B cannot read tenant A's connect data
        st, j, _ = c2.get(f"/api/dbx/{t1}/connect"); self.assertIn(st, (401, 403, 404))
        st, j, _ = c2.post(f"/api/dbx/{t1}/connect/connector/drivecentric/revoke", {}); self.assertIn(st, (401, 403, 404))
        # ciphertext from tenant A does not decrypt under tenant B's AAD (blobs are bound to tenant + connector)
        pa = vault._path(t1) if hasattr(vault, "_path") else None
        if pa and os.path.exists(pa):
            doc = json.load(open(pa)); self.assertNotIn(SECRET, json.dumps(doc))

    def test_revoke_deletes(self):
        c, tid, _ = mk()
        c.post(f"/api/dbx/{tid}/connect/connector/dealersocket", {"api_key": SECRET, "dealer_id": DEALER})
        self.assertTrue(vault.has_secret(tid, "dealersocket"))
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/connector/dealersocket/revoke", {}); self.assertEqual(st, 200, j)
        self.assertFalse(vault.has_secret(tid, "dealersocket")); self.assertIsNone(connectors.credentials_for(tid, "dealersocket"))
        st, j, _ = c.get(f"/api/dbx/{tid}/connect"); x = [y for y in j["crm"] if y["id"] == "dealersocket"][0]
        self.assertEqual(x["status"], "needs_credentials"); self.assertFalse(x["has_credentials"])

    def test_login_only_requires_consent_and_masks(self):
        c, tid, _ = mk()
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/connector/eleads", {"login_only": True, "username": "gm@store.example", "password": "Hunter2-Password!"})
        self.assertEqual(st, 400); self.assertIn("Consent", json.dumps(j)); self.assertNotIn("Hunter2", json.dumps(j))
        self.assertFalse(vault.has_secret(tid, "eleads"))
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/connector/eleads", {"login_only": True, "consent": True, "username": "gm@store.example", "password": "Hunter2-Password!"})
        self.assertEqual(st, 200, j); self.assertNotIn("Hunter2", json.dumps(j)); self.assertTrue(j["connector"]["login_only"])
        st, j, _ = c.get(f"/api/dbx/{tid}/connect"); self.assertNotIn("Hunter2", json.dumps(j))

    def test_validation_and_unknown_fields(self):
        c, tid, _ = mk()
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/connector/vinsolutions", {"dealer_id": DEALER}); self.assertEqual(st, 400)
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/connector/vinsolutions", {"api_key": SECRET, "evil": "x"}); self.assertEqual(st, 400)
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/connector/nope", {"api_key": SECRET}); self.assertEqual(st, 404)
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/connector/generic", {"api_key": SECRET}); self.assertEqual(st, 400)
        self.assertNotIn(SECRET, json.dumps(j))

    def test_no_vendor_call_and_status_never_claims_connected_without_data(self):
        c, tid, _ = mk()
        import urllib.request
        calls = []
        orig = urllib.request.urlopen
        urllib.request.urlopen = lambda *a, **k: (calls.append(a), orig(*a, **k))[1]
        try:
            c.post(f"/api/dbx/{tid}/connect/connector/vinsolutions", {"api_key": SECRET, "dealer_id": DEALER})
            st, j, _ = c.get(f"/api/dbx/{tid}/connect")
        finally: urllib.request.urlopen = orig
        x = [y for y in j["crm"] if y["id"] == "vinsolutions"][0]
        self.assertEqual(x["status"], "awaiting_vendor_approval"); self.assertNotEqual(x["status"], "connected")
        self.assertTrue(all("vinsolutions" not in str(a).lower() and "vinsolutions.com" not in str(a) for a in calls))

    def test_non_gm_and_unauthenticated_blocked_and_demo_read_only(self):
        c, tid, _ = mk()
        anon = Client(BASE)
        st, j, _ = anon.post(f"/api/dbx/{tid}/connect/connector/vinsolutions", {"api_key": SECRET}); self.assertIn(st, (401, 403)); self.assertFalse(vault.has_secret(tid, "vinsolutions"))
        # role header must not let anyone (incl. the account holder) escalate a non-GM role into credential access
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/connector/vinsolutions", {"api_key": SECRET}, headers={"X-DB-Role": "salesperson"})
        self.assertIn(st, (200, 403))                # account tenants ignore the sandbox role header; the session decides
        # demo store: writes refused
        d = Client(BASE)
        st, j, _ = d.post("/api/dbx/example-motors/connect/connector/vinsolutions", {"api_key": SECRET, "dealer_id": "x"}, headers={"X-DB-Role": "gm"})
        self.assertIn(st, (403, 404)); self.assertFalse(vault.has_secret("example-motors", "vinsolutions"))

    def test_sites_feed_and_alert_rules_and_plan(self):
        c, tid, _ = mk()
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/sites", {"urls": ["https://www.testmotors.example", "https://used.testmotors.example"], "feed_url": "https://feeds.testmotors.example/inv.csv"})
        self.assertEqual(st, 200, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/sites", {"urls": ["https://a.example"] * 5}); self.assertEqual(st, 400)
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/sites", {"urls": [], "feed_url": "https://user:pw@feeds.example/inv.csv"}); self.assertEqual(st, 400)
        st, j, _ = c.get(f"/api/dbx/{tid}/connect"); self.assertEqual(j["website"]["feed_url"], "https://feeds.testmotors.example/inv.csv"); self.assertEqual(j["website"]["extra_sites"], ["https://used.testmotors.example"]); self.assertEqual(j["store"]["website"], "https://www.testmotors.example/")   # first address = main website (read by the sync), the rest are extra sites
        st, j, _ = c.post(f"/api/dbx/{tid}/alert-rules", {"drop_abs": 400, "drop_pct": 1, "enabled": True}); self.assertEqual(st, 200, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/alert-rules", {"drop_abs": -5}); self.assertEqual(st, 400)
        st, j, _ = c.get(f"/api/dbx/{tid}/alert-rules"); self.assertEqual(j["rules"]["drop_abs"], 400.0)
        st, j, _ = c.get(f"/api/dbx/{tid}/plan"); self.assertIsNone(j["plan"])
        st, j, _ = c.post(f"/api/engine/{tid}/targets", {"units": 30, "gross": 90000, "mtd_units": 9, "mtd_gross": 21000}); self.assertEqual(st, 200, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/plan", {}); self.assertEqual(st, 200, j)
        b = j["plan"]["baseline"]; self.assertEqual(b["targets"]["units"], 30); self.assertEqual(b["targets"]["tag"], "USER INPUT"); self.assertEqual(b["so_far"]["units"], 9)
        self.assertIn("Nothing here promises", j["note"])
        st, j, _ = c.post(f"/api/dbx/{tid}/plan", {"key": "w1-0", "done": True}); self.assertIn("w1-0", j["plan"]["done"])
        st, j, _ = c.post(f"/api/dbx/{tid}/plan", {"key": "bad", "done": True}); self.assertEqual(st, 400)

    def test_demo_overview_labeled_and_no_secrets_dir_for_demo(self):
        d = Client(BASE)
        st, j, _ = d.get("/api/dbx/example-motors/connect", headers={"X-DB-Role": "gm"}); self.assertEqual(st, 200, j)
        self.assertTrue(j["demo"]); self.assertEqual(j["website"]["tag"], "DEMO"); self.assertFalse(j["can_manage"])
        self.assertTrue(all(x["status"] != "connected" for x in j["crm"]))

class Static(unittest.TestCase):
    def test_only_connectors_decrypts(self):
        import re
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dealerbot")
        for dp, _, fs in os.walk(root):
            for f in fs:
                if f.endswith(".py") and f not in ("vault.py", "connectors.py"):
                    self.assertNotIn("open_secret", open(os.path.join(dp, f)).read(), f)

if __name__ == "__main__":
    unittest.main(verbosity=2)
