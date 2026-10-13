"""CRM integration without vendor approval: ADF parse/build, per-store ADF intake (webhook + intake email routing), outbound ADF push
to the dealer's CRM webhook (approved items only), email path OFF, honest statuses, tenant isolation, no secrets in responses/logs."""
import unittest, json, os, sys, time, io, logging, contextlib, threading, http.server, socket
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
from harness import Client, security, db
from dealerbot import intake
from dealerbot.crm import adf as ADF, service as CS
from dealerbot.dbx import vault

HTTPD, BASE = H.start_server()
SECRET_HDR = "Bearer crm-SUPERSECRET-77aa66bb"
GOT = []
def fake_poster(url, body, headers, timeout=20):
    GOT.append({"url": url, "body": body.decode(), "headers": dict(headers)}); return 202, "accepted"
CS.POSTER = fake_poster
os.environ["DEALERBOT_INTAKE_EMAIL_DOMAIN"] = "leads.dealerbot.test"

def store(name="CRM Motors"):
    c = Client(BASE); st, j, _ = c.signup(f"crm{time.time_ns()}@m.example", name); assert st == 201, (st, j)
    t = db.one("SELECT key FROM tenants WHERE id=?", (j["tenant_id"],))
    return c, j["tenant_id"], t["key"], j["intake_secret"]

def post_adf(key, secret, xml):
    c = Client(BASE)
    return c.req("POST", f"/api/v2/intake/{key}/adf", raw=xml, ctype="application/xml", headers={"X-Lead-Secret": secret}, origin=False)

class Crm(unittest.TestCase):
    def setUp(self): security.LIMITER.reset_all(); GOT.clear()

    def test_adf_build_parse_roundtrip_and_escaping(self):
        lead = {"id": "l1", "first": "Ana <b>", "last": "O'Neil & Co", "email": "ana@example.com", "phone": "+14155550101", "comments": "Is it \"available\"? </comments><x>",
                "source": "CarGurus", "created_at": 1790000000, "vehicle": {"year": "2026", "make": "Chevrolet", "model": "Equinox", "trim": "LT", "vin": "3GNAXUEV0RL222222", "stock": "A101"}}
        x = ADF.build(lead, "CRM Motors", "appointment", appointment={"id": "a1", "start_ts": 1790100000, "status": "confirmed", "notes": "bring trade"}, approved_by="Pat")
        p = intake.parse_adf(x)
        self.assertEqual(p["first"], "Ana <b>"); self.assertEqual(p["last"], "O'Neil & Co"); self.assertEqual(p["email"], "ana@example.com")
        self.assertEqual(p["vehicle"]["model"], "Equinox"); self.assertEqual(p["vehicle"]["vin"], "3GNAXUEV0RL222222")
        self.assertIn("APPOINTMENT CONFIRMED", p["comments"]); self.assertIn("</comments><x>", p["comments"]); self.assertEqual(p["source"], "Dealer Bot")
        with self.assertRaises(Exception): intake.parse_adf('<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><adf><prospect><customer>&x;</customer></prospect></adf>')
        for f in sorted(os.listdir(os.path.join(H.ROOT, "dealerbot/integrations/vinsolutions/fixtures"))):
            if f.endswith(".xml") and "hostile" not in f:
                intake.parse_adf(open(os.path.join(H.ROOT, "dealerbot/integrations/vinsolutions/fixtures", f), "rb").read())

    def test_inbound_adf_webhook_and_email_isolation(self):
        a, atid, akey, asec = store("Alpha Motors"); b, btid, bkey, bsec = store("Beta Motors")
        st, j, _ = post_adf(akey, asec, H.adf(email="buyer1@example.com")); self.assertEqual(st, 201, j)
        st, j, _ = post_adf(akey, bsec, H.adf(email="buyer2@example.com")); self.assertEqual(st, 401, j)           # B's secret can't post into A
        self.assertEqual(db.one("SELECT COUNT(*) n FROM leads WHERE tenant_id=?", (atid,))["n"], 1)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM leads WHERE tenant_id=?", (btid,))["n"], 0)
        raw = (f"From: CarGurus <leads@cargurus.example>\r\nTo: {bkey}@leads.dealerbot.test\r\nSubject: New lead\r\nContent-Type: text/xml\r\n\r\n" + H.adf(email="emailbuyer@example.com")).encode()
        r = CS.route_inbound_email(raw); self.assertEqual(r.get("tenant"), btid, r)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM leads WHERE tenant_id=? AND email='emailbuyer@example.com'", (btid,))["n"], 1)
        self.assertEqual(CS.route_inbound_email(b"To: nobody@leads.dealerbot.test\r\n\r\nhi")["result"], "unrouted")
        st, j, _ = a.get(f"/api/dbx/{atid}/crm"); self.assertEqual(st, 200, j)
        self.assertEqual(j["inbound"]["email_address"], f"{akey}@leads.dealerbot.test"); self.assertTrue(j["inbound"]["adf_url"].endswith(f"/api/v2/intake/{akey}/adf"))
        vs = {x["id"]: x for x in j["crms"]}
        self.assertEqual(set(vs), {"vinsolutions", "dealersocket", "eleads", "elead_cdk", "tekion", "drivecentric", "generic"})
        for x in j["crms"]:
            self.assertIn("not a partner", x["partner_claim"]); self.assertTrue(x["steps"])
            api = [pp for pp in x["paths"] if pp["kind"] == "api"][0]["status"]; self.assertIn(api, ("awaiting_vendor_approval", "not_applicable"))
        st, j, _ = b.get(f"/api/dbx/{atid}/crm"); self.assertIn(st, (401, 403, 404))

    def test_outbound_push_approved_only_secret_never_leaks(self):
        c, tid, key, sec = store()
        o, otid, okey, osec = store("Other Motors")
        st, j, _ = post_adf(key, sec, H.adf(email="pushme@example.com")); lid = j["lead_id"]
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/outbound", {"crm": "vinsolutions", "mode": "webhook", "webhook_url": "http://crm.example/adf"}); self.assertEqual(st, 400, j)   # https only
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/outbound", {"crm": "vinsolutions", "mode": "webhook", "webhook_url": "https://crm.example/adf", "auth_header_name": "Host", "auth_header_value": "x"}); self.assertEqual(st, 400, j)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            st, j, _ = c.post(f"/api/dbx/{tid}/crm/outbound", {"crm": "vinsolutions", "mode": "webhook", "webhook_url": "https://crm.example/adf", "auth_header_name": "Authorization", "auth_header_value": SECRET_HDR})
            self.assertEqual(st, 200, j); self.assertNotIn(SECRET_HDR, json.dumps(j)); self.assertTrue(j["outbound"]["has_auth_secret"])
            st, j, _ = c.post(f"/api/dbx/{tid}/crm/push", {"kind": "lead", "id": lid}); self.assertEqual(st, 409, j)          # not approved yet
            db.run("UPDATE leads SET first_approved_at=? WHERE id=?", (time.time(), lid))
            st, j, _ = o.post(f"/api/dbx/{otid}/crm/push", {"kind": "lead", "id": lid}); self.assertEqual(st, 409 if j.get("error", "").startswith("CRM delivery is off") else 404, j)   # other store can't reach it
            st, j, _ = o.post(f"/api/dbx/{tid}/crm/push", {"kind": "lead", "id": lid}); self.assertIn(st, (401, 403, 404))
            st, j, _ = c.post(f"/api/dbx/{tid}/crm/push", {"kind": "lead", "id": lid}); self.assertEqual(st, 200, j); self.assertTrue(j["ok"], j)
            st, ov, _ = c.get(f"/api/dbx/{tid}/crm"); st2, prev, _ = c.get(f"/api/dbx/{tid}/crm/adf?kind=lead&id={lid}")
        self.assertEqual(len(GOT), 1); self.assertEqual(GOT[0]["headers"]["Authorization"], SECRET_HDR)
        self.assertEqual(intake.parse_adf(GOT[0]["body"])["email"], "pushme@example.com")
        self.assertNotIn(SECRET_HDR, json.dumps(ov)); self.assertNotIn(SECRET_HDR, json.dumps(prev)); self.assertNotIn(SECRET_HDR, buf.getvalue())
        self.assertNotIn(SECRET_HDR, open(os.path.join(CS._dir(tid), "crm_push.jsonl")).read()); self.assertNotIn(SECRET_HDR, open(os.path.join(CS._dir(tid), "crm_out.json")).read())
        self.assertNotIn(SECRET_HDR.encode(), open(vault._path(tid), "rb").read())       # encrypted at rest
        vsol = [x for x in ov["crms"] if x["id"] == "vinsolutions"][0]; self.assertEqual(vsol["status"], "connected_adf")
        self.assertTrue(any(p["kind"] == "lead" and p["pushed"] for p in ov["pushable"]))
        # appointment push + email path stays OFF
        st, j, _ = c.post("/api/v2/appointments", {"lead_id": lid, "start": time.time() + 86400, "notes": "test drive"}); self.assertIn(st, (200, 201), j)
        aid = j.get("appointment_id") or j.get("id")
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/push", {"kind": "appointment", "id": aid}); self.assertEqual(st, 200, j); self.assertIn("APPOINTMENT", GOT[-1]["body"])
        c.post(f"/api/dbx/{tid}/crm/outbound", {"crm": "vinsolutions", "mode": "email", "email_to": "adf-intake@crm.example"})
        n = len(GOT); st, j, _ = c.post(f"/api/dbx/{tid}/crm/push", {"kind": "lead", "id": lid}); self.assertEqual(st, 200, j)
        self.assertEqual(j["result"], "email_off"); self.assertFalse(j["ok"]); self.assertEqual(len(GOT), n)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (tid,))["n"], 0)

    def test_test_leads_never_pushed_and_demo_read_only(self):
        c, tid, key, sec = store()
        st, j, _ = c.post("/api/v2/leads/test", {}); tl = j["lead_id"]
        db.run("UPDATE leads SET first_approved_at=? WHERE id=?", (time.time(), tl))
        c.post(f"/api/dbx/{tid}/crm/outbound", {"crm": "generic", "mode": "webhook", "webhook_url": "https://crm.example/adf"})
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/push", {"kind": "lead", "id": tl}); self.assertEqual(st, 409, j)
        anon = Client(BASE)
        st, j, _ = anon.get("/api/dbx/example-motors/crm", headers={"X-DB-Role": "gm"}); self.assertEqual(st, 200, j); self.assertTrue(j["demo"]); self.assertNotIn("inbound", j)
        st, j, _ = anon.post("/api/dbx/example-motors/crm/outbound", {"mode": "off"}, headers={"X-DB-Role": "gm"}); self.assertEqual(st, 403, j)

if __name__ == "__main__":
    unittest.main()
