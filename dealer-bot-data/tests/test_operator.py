"""'Sign in as the dealer' operator, proven ONLY against the local MOCK platforms (dealerbot/opmode/mock_platform.py).
Never points at a real vendor site. Covers: GM-only credentials, encryption + no secret leakage, login, session expiry -> re-login,
MFA pause/resume via a manager-entered code, captcha -> needs a person, read inventory + leads, approval-gated write with screenshot,
customer sends OFF by default, real-host gate, disconnect wipes."""
import os, sys, tempfile, time, json, urllib.request, glob
_T = tempfile.mkdtemp(prefix="dbx-op-")
os.environ["DEALERBOT_CONNECT_STATE"] = os.path.join(_T, "connect")
os.environ["DEALERBOT_SECRET_KEY_FILE"] = os.path.join(_T, "secret.key")
os.environ["DEALERBOT_OPERATOR_DELAY"] = "0"; os.environ["DEALERBOT_OPERATOR_MFA_WAIT"] = "30"
os.environ.pop("DEALERBOT_OPERATOR_REAL", None)
import unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
from harness import Client, security
from dealerbot.opmode import mock_platform as MP, core as OPC
from dealerbot.dbx import vault

HTTPD, BASE = H.start_server()
MSRV, MBASE = MP.start()
os.environ["DEALERBOT_OPERATOR_MOCK_ORIGIN"] = MBASE
SECRET = "mock-pass"

def store():
    c = Client(BASE); st, j, _ = c.signup(f"o{time.time_ns()}@m.example", "Operator Motors"); assert st == 201, (st, j)
    H.write_inventory(j["tenant_id"], [H.unit()])
    return c, j["tenant_id"]

def wait_job(c, tid, jid, t=60, want=("done", "stopped", "error")):
    end = time.time() + t
    while time.time() < end:
        st, j, _ = c.get(f"/api/dbx/{tid}/operator")
        job = next((x for x in j["jobs"] if x["id"] == jid), None)
        if job and job["status"] in want: return job, j
        time.sleep(0.3)
    raise AssertionError("job timeout " + jid)

def mget(path): return json.loads(urllib.request.urlopen(MBASE + path, timeout=10).read())

class Operator(unittest.TestCase):
    def setUp(self): security.LIMITER.reset_all()

    def creds(self, c, tid, p, user, **kw):
        body = {"username": user, "password": SECRET, "staff_user": "Dana (Dealer Bot seat)", "consent": True, "login_url": f"{MBASE}/{p}/login", **kw}
        return c.post(f"/api/dbx/{tid}/operator/{p}/credentials", body)

    def test_credentials_rules_and_no_leak(self):
        c, tid = store()
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/vinsolutions/credentials", {"username": "u", "password": "x", "staff_user": "Dana", "login_url": f"{MBASE}/vinsolutions/login"})
        self.assertEqual(st, 400); self.assertTrue(any("consent" in d for d in j["details"]))
        st, j, _ = self.creds(c, tid, "vinsolutions", "dealer.bot@store", login_url="https://evil.example/login"); self.assertEqual(st, 400, j)
        st, j, _ = self.creds(c, tid, "vinsolutions", "dealer.bot@store", login_url="http://apps.vinmanager.com/"); self.assertEqual(st, 400, j)
        st, raw, _ = self.creds(c, tid, "vinsolutions", "dealer.bot@store"); self.assertEqual(st, 200, raw)
        txt = json.dumps(raw); self.assertNotIn(SECRET, txt); self.assertNotIn("dealer.bot@store", txt)
        P = {x["platform"]: x for x in raw["platforms"]}
        self.assertEqual(P["vinsolutions"]["status"], "saved_unverified"); self.assertTrue(P["vinsolutions"]["saved"].startswith("•••• saved "))
        self.assertIn("Unverified until first real login", P["vinsolutions"]["map_note"])
        # encrypted at rest: no plaintext anywhere in the state dir
        for f in glob.glob(os.path.join(vault.STATE, tid, "**"), recursive=True):
            if os.path.isfile(f): self.assertNotIn(SECRET.encode(), open(f, "rb").read(), f)
        st, j, _ = c.get(f"/api/dbx/{tid}/connections"); self.assertNotIn(SECRET, json.dumps(j))
        self.assertEqual({x["id"]: x for x in j["plugins"]}["vinsolutions"]["state"], "saved_unverified")
        # a real vendor host can be saved but never signed in to while the real gate is off (no traffic to the vendor)
        st, j, _ = self.creds(c, tid, "tekion", "seat@store", login_url="https://app.tekioncloud.com/login"); self.assertEqual(st, 200, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/tekion/verify", {}); self.assertEqual(st, 409, j); self.assertIn("switched off", j.get("error", "") + json.dumps(j))
        # disconnect wipes
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/tekion/disconnect", {}); self.assertEqual(st, 200, j)
        self.assertFalse(vault.has_secret(tid, "op_tekion")); self.assertEqual({x["platform"]: x for x in j["platforms"]}["tekion"]["status"], "not_connected")
        acts = [a["action"] for a in OPC.audit_list(tid, 100)]
        self.assertIn("credential.saved", acts); self.assertIn("credential.deleted", acts)
        self.assertNotIn(SECRET, open(os.path.join(vault.STATE, tid, "operator_audit.jsonl")).read())

    def test_gm_only_unit(self):
        from dealerbot.profit import engine as EN
        from dealerbot.pricing.store import Scope
        c, tid = store()
        ctx = EN.Ctx(tid, {}, Scope(tid), "sam", "gsm", "account")
        with self.assertRaises(PermissionError): OPC.save_credentials(ctx, "vauto", {"username": "a", "password": "b", "staff_user": "x", "consent": True})
        demo = EN.Ctx(tid, {"demo": True}, Scope(tid), "x", "gm", "sandbox")
        with self.assertRaises(OPC.OpErr): OPC.save_credentials(demo, "vauto", {"username": "a", "password": "b", "staff_user": "x", "consent": True})

    def test_login_reads_expiry_relogin(self):
        c, tid = store()
        st, j, _ = self.creds(c, tid, "vinsolutions", "seat@store"); self.assertEqual(st, 200, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/vinsolutions/verify", {}); self.assertEqual(st, 200, j)
        job, s = wait_job(c, tid, j["job_id"]); self.assertEqual(job["status"], "done", job)
        P = {x["platform"]: x for x in s["platforms"]}; self.assertEqual(P["vinsolutions"]["status"], "signed_in")
        self.assertTrue(P["vinsolutions"]["discovery"]["pages"]["leads"]["opened"]); self.assertFalse(P["vinsolutions"]["map_verified"])   # mock never verifies a real map
        self.assertTrue(vault.has_secret(tid, "op_vinsolutions_session"))
        n0 = mget("/vinsolutions/__writes")["logins"]
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/vinsolutions/read-leads", {}); job, s = wait_job(c, tid, j["job_id"]); self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["result"]["n"], 2); self.assertEqual(mget("/vinsolutions/__writes")["logins"], n0)   # stored session reused, no new login
        from dealerbot.integrations.vinsolutions import store as vs
        self.assertTrue(any(l["source"].startswith("Signed in to VinSolutions") for l in vs.leads(tid)))
        urllib.request.urlopen(MBASE + "/vinsolutions/__expire").read()
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/vinsolutions/read-inventory", {}); job, s = wait_job(c, tid, j["job_id"]); self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["relogins"], 1); self.assertEqual(job["result"]["n"], 3); self.assertEqual(mget("/vinsolutions/__writes")["logins"], n0 + 1)
        st, j, _ = c.get(f"/api/dbx/{tid}/connections"); self.assertEqual({x["id"]: x for x in j["plugins"]}["vinsolutions"]["state"], "signed_in")
        # wrong password -> login failed with reason
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/tekion/credentials", {"username": "seat", "password": "wrong", "staff_user": "Dana", "consent": True, "login_url": f"{MBASE}/tekion/login"}); self.assertEqual(st, 200)
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/tekion/verify", {}); job, s = wait_job(c, tid, j["job_id"]); self.assertEqual(job["status"], "stopped")
        P = {x["platform"]: x for x in s["platforms"]}; self.assertEqual(P["tekion"]["status"], "login_failed"); self.assertIn("Invalid", P["tekion"]["label"])

    def test_vauto_inventory_read_imports(self):
        c, tid = store()
        self.creds(c, tid, "vauto", "seat@store")
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/vauto/read-inventory", {}); job, _ = wait_job(c, tid, j["job_id"]); self.assertEqual(job["status"], "done", job)
        st, j, _ = c.get(f"/api/dbx/{tid}/connections"); v = {x["id"]: x for x in j["plugins"]}["vauto"]
        self.assertEqual(v["state"], "signed_in"); self.assertEqual(v["last_import"]["via"], "Signed in to vAuto")

    def test_mfa_pause_resume_and_captcha(self):
        c, tid = store()
        self.creds(c, tid, "tekion", "mfa.seat@store")
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/tekion/verify", {}); jid = j["job_id"]
        end = time.time() + 30; task = None
        while time.time() < end and not task:
            st, s, _ = c.get(f"/api/dbx/{tid}/operator"); task = next((t for t in s["tasks"] if t["kind"] == "mfa"), None); time.sleep(0.3)
        self.assertIsNotNone(task); self.assertEqual({x["platform"]: x for x in s["platforms"]}["tekion"]["status"], "needs_code")
        st, r, _ = c.post(f"/api/dbx/{tid}/operator/tasks/{task['id']}", {"code": "246810"}); self.assertEqual(st, 200, r)
        job, s = wait_job(c, tid, jid); self.assertEqual(job["status"], "done", job)
        self.assertEqual({x["platform"]: x for x in s["platforms"]}["tekion"]["status"], "signed_in"); self.assertFalse(s["tasks"])
        self.assertNotIn("246810", open(os.path.join(vault.STATE, tid, "operator_audit.jsonl")).read() + open(os.path.join(vault.STATE, tid, "operator.json")).read())
        self.creds(c, tid, "vinsolutions", "captcha.seat@store")
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/vinsolutions/verify", {}); job, s = wait_job(c, tid, j["job_id"]); self.assertEqual(job["status"], "stopped")
        self.assertEqual({x["platform"]: x for x in s["platforms"]}["vinsolutions"]["status"], "needs_person")
        self.assertTrue(any(t["kind"] == "captcha" for t in s["tasks"]))

    def test_write_requires_approval_and_screenshot(self):
        c, tid = store()
        self.creds(c, tid, "vinsolutions", "seat@store")
        before = len(mget("/vinsolutions/__writes")["writes"])
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/vinsolutions/write", {"action": "schedule_appointment", "params": {"lead_ref": "VS-1001", "when": "2026-10-12 10:30", "type": "appointment", "note": "Test drive"}})
        self.assertEqual(st, 200, j); wid = j["write"]["id"]; self.assertEqual(j["write"]["status"], "pending_approval")
        time.sleep(1); self.assertEqual(len(mget("/vinsolutions/__writes")["writes"]), before)   # nothing happens before approval
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/vinsolutions/write", {"action": "send_follow_up", "params": {"lead_ref": "VS-1001", "subject": "hi", "body": "x"}}); self.assertEqual(st, 409, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/writes/{wid}", {"decision": "approve"}); self.assertEqual(st, 200, j)
        job, s = wait_job(c, tid, j["job_id"]); self.assertEqual(job["status"], "done", job)
        w = next(x for x in s["writes"] if x["id"] == wid); self.assertEqual(w["status"], "done"); self.assertIn("Saved: appointment", w["confirmation"]); self.assertTrue(w["shot"])
        W = mget("/vinsolutions/__writes")["writes"]; self.assertEqual(W[-1]["ref"], "VS-1001"); self.assertEqual(W[-1]["fields"]["note"], "Test drive")
        st, j, _ = c.get(f"/api/dbx/{tid}/operator/writes/{wid}/shot"); self.assertEqual(st, 200); self.assertTrue(j["png_b64"].startswith("iVBOR"))
        st, j, _ = c.post(f"/api/dbx/{tid}/operator/writes/{wid}", {"decision": "approve"}); self.assertEqual(st, 409)
        a = [x for x in OPC.audit_list(tid, 100) if x["action"].startswith("write.")]
        self.assertEqual([x["action"] for x in reversed(a)], ["write.requested", "write.approved", "write.schedule_appointment"])
        self.assertTrue(a[0]["detail"]["screenshot"].endswith(".png"))

if __name__ == "__main__":
    unittest.main()
