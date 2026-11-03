"""White-label multi-tenant platform: tenant isolation, approval gating, per-tenant credential encryption, billing off by default,
no placeholder links. Isolated temp data dir; no network; nothing is sent."""
import unittest, json, os, sys, time, hashlib, hmac, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
from harness import Client, engine
os.environ["DEALERBOT_WL_DIR"] = os.path.join(H.TMP, "wl")
os.environ["DEALERBOT_SENDING_ENABLED"] = "0"
for k in ("STRIPE_SECRET_KEY", "STRIPE_PRICE_ID", "STRIPE_WEBHOOK_SECRET"): os.environ.pop(k, None)
from dealerbot.wl import api as wl_api, store, crypto, workers, billing, connections

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEST_KEY = "test-review-key-" + "x" * 20          # test fixture only, not the real pilot key
PILOT = "stevens-creek-chevrolet"
os.makedirs(os.path.join(engine.TENANTS, PILOT), exist_ok=True)
with open(os.path.join(engine.TENANTS, PILOT, "config.json"), "w") as f: json.dump({"review_key_sha256": hashlib.sha256(TEST_KEY.encode()).hexdigest()}, f)
wl_api.boot(os.path.join(REPO, "seed", "wl"))
HTTPD, BASE = H.start_server()
SECRET = "Sup3r-Secret-Passw0rd-zz9"

def mk(name):
    c = Client(BASE)
    st, j, _ = c.post("/api/wl/signup", {"dealership_name": name, "rooftop_address": "1 Test St, Testville, TX", "gm_name": "Pat GM", "gm_email": f"gm{time.time_ns()}@t.example",
                                         "password": "correct horse battery", "role": "General Manager", "preset": "chevrolet"})
    assert st == 201, (st, j)
    return c, j["tid"], {"X-DB-Store-Token": j["store_token"]}

class Base(unittest.TestCase):
    def setUp(self): wl_api._rl.clear()

class Isolation(Base):
    def test_cross_tenant_reads_and_writes_are_404(self):
        c, a, ha = mk("Alpha Motors"); _, b, hb = mk("Bravo Motors")
        for p in ("dashboard", "me", "connections", "approvals", "jobs", "actions", "usage", "billing", "automation"):
            self.assertEqual(c.get(f"/api/wl/t/{a}/{p}", headers=ha)[0], 200, p)
            self.assertEqual(c.get(f"/api/wl/t/{b}/{p}", headers=ha)[0], 404, p)
        for p, body in (("brand", {"display_name": "Hacked"}), ("connections/vinsolutions", {"fields": {"username": "x", "password": "y"}}),
                        ("jobs", {"category": "pricing", "input": {}}), ("automation", {"automation": {"pricing": True}}), ("golive", {})):
            self.assertEqual(c.post(f"/api/wl/t/{b}/{p}", body, headers=ha)[0], 404, p)
        self.assertEqual(store.tenant(b)["brand"]["display_name"], "Bravo Motors")
        self.assertFalse(workers.settings(b)["automation"]["pricing"])

    def test_tenant_param_alone_is_not_trusted(self):
        c, a, ha = mk("Charlie Motors")
        self.assertIn(c.get(f"/api/wl/t/{a}/dashboard")[0], (403, 404))   # no credential: brand only
        self.assertEqual(c.get(f"/api/wl/t/{a}/dashboard", headers={"X-DB-Store-Token": "dbs_bogus"})[0], 403)
        self.assertEqual(c.get(f"/api/wl/t/{a}/dashboard", headers={"X-DB-Review": TEST_KEY})[0], 404)   # pilot key is not valid for other stores

    def test_pilot_is_key_gated_and_name_hidden(self):
        c = Client(BASE)
        for p in ("brand", "dashboard"):
            st, j, _ = c.get(f"/api/wl/t/{PILOT}/{p}"); self.assertEqual(st, 404); self.assertNotIn("Stevens", json.dumps(j))
        self.assertEqual(c.get(f"/api/wl/t/{PILOT}/dashboard", headers={"X-DB-Review": "wrong"})[0], 404)
        st, j, _ = c.get(f"/api/wl/t/{PILOT}/dashboard", headers={"X-DB-Review": TEST_KEY}); self.assertEqual(st, 200)
        self.assertEqual(j["store"]["preset"], "chevrolet")
        _, a, ha = mk("Delta Motors")
        self.assertEqual(c.get(f"/api/wl/t/{PILOT}/dashboard", headers=ha)[0], 404)
        st, j, _ = c.get("/api/wl/resolve?tid=" + PILOT); self.assertEqual(st, 404)

    def test_demo_store_public_but_cannot_store_creds(self):
        c = Client(BASE)
        self.assertEqual(c.get("/api/wl/t/example-motors/dashboard")[0], 200)
        self.assertIn(c.post("/api/wl/t/example-motors/connections/vinsolutions", {"fields": {"username": "a", "password": "b"}})[0], (403, 404))

    def test_data_dirs_are_separate(self):
        c, a, ha = mk("Echo Motors"); _, b, hb = mk("Foxtrot Motors")
        c.post(f"/api/wl/t/{a}/jobs", {"category": "leads", "input": {"customer_name": "Only Alpha", "contact": "a@x.example"}}, headers=ha)
        st, j, _ = c.get(f"/api/wl/t/{b}/approvals", headers=hb)
        self.assertNotIn("Only Alpha", json.dumps(j))
        self.assertNotEqual(store.tdir(a), store.tdir(b))
        with self.assertRaises(Exception): store.tdir("../" + a)

class Encryption(Base):
    def test_no_plaintext_on_disk_or_in_responses(self):
        c, a, ha = mk("Golf Motors")
        st, j, _ = c.post(f"/api/wl/t/{a}/connections/vinsolutions", {"fields": {"username": "bot-user", "password": SECRET}}, headers=ha)
        self.assertEqual(st, 200, j); self.assertNotIn(SECRET, json.dumps(j))
        for p in ("connections", "me", "dashboard", "actions"):
            self.assertNotIn(SECRET, json.dumps(c.get(f"/api/wl/t/{a}/{p}", headers=ha)[1]))
        st, j, _ = c.post(f"/api/wl/t/{a}/connections/vinsolutions/test", {}, headers=ha); self.assertNotIn(SECRET, json.dumps(j))
        for fp in glob.glob(os.path.join(H.TMP, "**", "*"), recursive=True):
            if os.path.isfile(fp):
                with open(fp, "rb") as f: self.assertNotIn(SECRET.encode(), f.read(), fp)
        self.assertEqual(crypto.open_(a, "vinsolutions")["password"], SECRET)

    def test_per_tenant_keys_and_aad(self):
        _, a, _ = mk("Hotel Motors"); _, b, _ = mk("India Motors")
        self.assertNotEqual(crypto.tenant_key(a), crypto.tenant_key(b))
        crypto.put(a, "vauto", {"password": SECRET})
        sa = store.read(a, "secrets.json"); store.write(b, "secrets.json", sa)   # copy A's ciphertext into B
        with self.assertRaises(Exception): crypto.open_(b, "vauto")
        s2 = dict(sa); s2["dms"] = s2["vauto"]; store.write(a, "secrets.json", s2)  # swap tool slot: AAD mismatch
        with self.assertRaises(Exception): crypto.open_(a, "dms")

    def test_status_never_fakes_connected(self):
        c, a, ha = mk("Juliet Motors")
        c.post(f"/api/wl/t/{a}/connections/vauto", {"fields": {"username": "u", "password": "p"}}, headers=ha)
        st, j, _ = c.post(f"/api/wl/t/{a}/connections/vauto/test", {}, headers=ha)
        self.assertEqual(st, 200)
        statuses = {t["id"]: t["status"] for t in c.get(f"/api/wl/t/{a}/connections", headers=ha)[1]["tools"]}
        self.assertNotIn("connected", statuses.values()); self.assertEqual(statuses["vauto"], "saved_verifying")

class Approval(Base):
    def _draft(self):
        c, a, ha = mk("Kilo Motors")
        st, j, _ = c.post(f"/api/wl/t/{a}/jobs", {"category": "leads", "input": {"customer_name": "Sam", "contact": "sam@x.example"}}, headers=ha)
        self.assertIn(st, (200, 202), j); return c, a, ha, j["job"]["drafts"][0]

    def test_execute_requires_approval_and_never_executes(self):
        c, a, ha, did = self._draft()
        with self.assertRaises(workers.WErr): workers.execute(a, did)
        st, j, _ = c.post(f"/api/wl/t/{a}/approvals/{did}/approve", {"approver": "Pat GM"}, headers=ha); self.assertEqual(st, 200, j)
        d = next(x for x in workers.drafts(a) if x["id"] == did)
        self.assertEqual(d["decided_by"], "Pat GM"); self.assertEqual(d["execution"]["status"], "not_executed")
        os.environ["DEALERBOT_SENDING_ENABLED"] = "1"
        try:
            workers.execute(a, did); d = next(x for x in workers.drafts(a) if x["id"] == did)
            self.assertEqual(d["execution"]["status"], "not_executed")
        finally: os.environ["DEALERBOT_SENDING_ENABLED"] = "0"
        acts = [x["status"] for x in workers.actions(a)]; self.assertNotIn("executed", acts)

    def test_approve_needs_named_approver_and_reject_works(self):
        c, a, ha, did = self._draft()
        self.assertEqual(c.post(f"/api/wl/t/{a}/approvals/{did}/approve", {"approver": ""}, headers=ha)[0], 400)
        self.assertEqual(c.post(f"/api/wl/t/{a}/approvals/{did}/reject", {"approver": "Pat GM"}, headers=ha)[0], 200)
        self.assertEqual(c.post(f"/api/wl/t/{a}/approvals/{did}/approve", {"approver": "Pat GM"}, headers=ha)[0], 409)

    def test_automation_defaults_off_and_golive_needs_authorization(self):
        c, a, ha = mk("Lima Motors")
        self.assertFalse(any(workers.settings(a)["automation"].values()))
        self.assertEqual(c.post(f"/api/wl/t/{a}/golive", {}, headers=ha)[0], 409)
        st, j, _ = c.post(f"/api/wl/t/{a}/authorize", {"signer_name": "Pat GM", "signer_title": "GM", "signature": "Pat GM", "accept_access": True, "accept_approval_mode": True}, headers=ha)
        self.assertEqual(st, 200, j)
        st, j, _ = c.post(f"/api/wl/t/{a}/golive", {}, headers=ha); self.assertEqual(st, 200, j)
        self.assertEqual(store.tenant(a)["bot_mode"], "draft_approval")
        self.assertFalse(any(workers.settings(a)["automation"].values()))

    def test_no_placeholder_links_in_drafts(self):
        for tid in ("example-motors",):
            for d in workers.drafts(tid): self.assertIsNone(workers.PLACEHOLDER_RE.search(d["body"]), d["body"])
        with self.assertRaises(workers.WErr): workers.no_placeholders("see [LINK] here")
        self.assertEqual(workers.no_placeholders("Labels: [USER INPUT]"), "Labels: [USER INPUT]")

class Billing(Base):
    def test_billing_off_without_keys_and_no_network(self):
        called = []
        import urllib.request as ur
        orig = ur.urlopen; ur.urlopen = lambda *a, **k: called.append(a) or (_ for _ in ()).throw(AssertionError("network"))
        try:
            c, a, ha = mk("Mike Motors")
            st, j, _ = c.get(f"/api/wl/t/{a}/billing", headers=ha)
            self.assertIn("not configured", json.dumps(j).lower())
            st, j, _ = c.post(f"/api/wl/t/{a}/billing/checkout", {}, headers=ha); self.assertNotEqual(st, 200)
        finally: ur.urlopen = orig
        self.assertEqual(called, [])

    def test_pilot_billing_inactive(self):
        self.assertFalse(billing.store_enabled(PILOT))
        self.assertIn("inactive", billing.status(PILOT)["message"].lower())

    def test_webhook_signature(self):
        sec, body, t = "whsec_test", b'{"type":"ping"}', int(time.time())
        sig = hmac.new(sec.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
        self.assertTrue(billing.verify_signature(body, f"t={t},v1={sig}", sec))
        self.assertFalse(billing.verify_signature(body, f"t={t},v1={'0' * 64}", sec))
        self.assertFalse(billing.verify_signature(body, f"t={t - 1000},v1={sig}", sec))

if __name__ == "__main__": unittest.main()
