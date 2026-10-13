"""Three pillars: drive-over gap (USER INPUT), lead scheduling -> ADF to the dealer's CRM webhook, scheduled posts (never published)."""
import unittest, json, os, sys, time, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
from harness import Client, security, db
from dealerbot import intake
from dealerbot.crm import service as CS

HTTPD, BASE = H.start_server()
GOT = []
def fake_poster(url, body, headers, timeout=20):
    GOT.append({"url": url, "body": body.decode(), "headers": dict(headers)}); return 202, "accepted"
CS.POSTER = fake_poster

def store(name="Pillar Motors"):
    c = Client(BASE); st, j, _ = c.signup(f"p{time.time_ns()}@m.example", name); assert st == 201, (st, j)
    tid = j["tenant_id"]; t = db.one("SELECT key FROM tenants WHERE id=?", (tid,))
    H.write_inventory(tid, [H.unit(), H.unit("1TESTVIN0000000002", "T101", "Equinox", "RS", 31990.0), H.unit("1TESTVIN0000000003", "T102", "Trax", "LS", 21195.0)])
    return c, tid, t["key"], j["intake_secret"]

def post_adf(key, secret, xml):
    return Client(BASE).req("POST", f"/api/v2/intake/{key}/adf", raw=xml, ctype="application/xml", headers={"X-Lead-Secret": secret}, origin=False)

class Pillars(unittest.TestCase):
    def setUp(self): security.LIMITER.reset_all(); GOT.clear()

    def test_drive_gap_default_and_user_input(self):
        c, tid, _, _ = store()
        st, j, _ = c.get(f"/api/dbx/{tid}/price-prefs"); self.assertEqual(st, 200, j)
        self.assertEqual(j["drive_gap"], 1000); self.assertTrue(j["is_default"]); self.assertEqual(j["tag"], "USER INPUT")
        self.assertIn("rule of thumb", j["note"]); self.assertIn("not a statistic", j["note"])
        st, j, _ = c.post(f"/api/dbx/{tid}/price-prefs", {"drive_gap": "$1,500"}); self.assertEqual(st, 200, j); self.assertEqual(j["drive_gap"], 1500); self.assertFalse(j["is_default"])
        st, j, _ = c.post(f"/api/dbx/{tid}/price-prefs", {"drive_gap": 99999}); self.assertEqual(st, 400, j)
        anon = Client(BASE)   # demo sandbox: per browser
        st, j, _ = anon.get("/api/dbx/example-motors/price-prefs", headers={"X-DB-Role": "gm"}); self.assertEqual(j["drive_gap"], 1000)
        st, j, _ = anon.post("/api/dbx/example-motors/price-prefs", {"drive_gap": 800}, headers={"X-DB-Role": "salesperson"}); self.assertEqual(st, 403, j)

    def test_schedule_lead_and_send_adf_to_crm(self):
        c, tid, key, sec = store()
        st, j, _ = post_adf(key, sec, H.adf(email="sched@example.com")); self.assertEqual(st, 201, j); lid = j["lead_id"]
        st, j, _ = c.get(f"/api/dbx/{tid}/crm/leads"); self.assertEqual(st, 200, j)
        self.assertTrue(any(l["id"] == lid for l in j["leads"])); self.assertIn(j["leads"][0]["state"], ("HOT", "AT RISK", "FOLLOW-UP", "REACTIVATION", "ANSWERED", "APPOINTMENT", "OLDER"))
        when = (datetime.datetime.now() + datetime.timedelta(days=2)).strftime("%Y-%m-%dT10:30")
        # delivery off -> stored, not sent
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/schedule", {"lead_id": lid, "when": when, "type": "appointment", "note": "test drive"}); self.assertEqual(st, 201, j)
        self.assertEqual(j["crm"]["result"], "delivery_off"); self.assertEqual(len(GOT), 0)
        sid1 = j["schedule"]["id"]
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/schedule", {"lead_id": lid, "when": when, "type": "nope"}); self.assertEqual(st, 400, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/schedule", {"lead_id": "l_doesnotexist", "when": when}); self.assertEqual(st, 404, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/schedule", {"lead_id": lid, "when": "2020-01-01T10:00"}); self.assertEqual(st, 400, j)
        # webhook on -> follow-up goes to the CRM as ADF
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/outbound", {"crm": "vinsolutions", "mode": "webhook", "webhook_url": "https://crm.example/adf"}); self.assertEqual(st, 200, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/schedule", {"lead_id": lid, "when": when, "type": "followup", "note": "call back"}); self.assertEqual(st, 201, j)
        self.assertTrue(j["crm"]["ok"], j); self.assertEqual(len(GOT), 1)
        p = intake.parse_adf(GOT[0]["body"]); self.assertEqual(p["email"], "sched@example.com"); self.assertIn("FOLLOW-UP SCHEDULED", p["comments"])
        self.assertEqual(GOT[0]["headers"]["X-DealerBot-Event"], "approved_schedule")
        # the earlier appointment can be pushed now; ADF preview works
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/push", {"kind": "schedule", "id": sid1}); self.assertEqual(st, 200, j); self.assertTrue(j["ok"], j); self.assertIn("APPOINTMENT CONFIRMED", GOT[-1]["body"])
        st, j, _ = c.get(f"/api/dbx/{tid}/crm/adf?kind=schedule&id={sid1}"); self.assertEqual(st, 200, j); self.assertIn("<adf>", j["adf"])
        st, j, _ = c.get(f"/api/dbx/{tid}/crm"); self.assertTrue(any(x["kind"] == "schedule" and x["pushed"] for x in j["pushable"]))
        st, j, _ = c.get(f"/api/dbx/{tid}/crm/leads"); l = [x for x in j["leads"] if x["id"] == lid][0]
        self.assertEqual(len(l["schedules"]), 2); self.assertEqual(len(j["upcoming"]), 2)
        st, j, _ = c.post(f"/api/dbx/{tid}/crm/schedule/{sid1}/cancel", {}); self.assertEqual(st, 200, j)
        st, j, _ = c.get(f"/api/dbx/{tid}/crm/leads"); self.assertEqual(len(j["upcoming"]), 1)
        # other store cannot touch it
        o, otid, _, _ = store("Other Motors")
        st, j, _ = o.post(f"/api/dbx/{tid}/crm/schedule", {"lead_id": lid, "when": when}); self.assertIn(st, (401, 403, 404))
        st, j, _ = o.post(f"/api/dbx/{otid}/crm/schedule", {"lead_id": lid, "when": when}); self.assertEqual(st, 404, j)

    def test_demo_schedule_never_sends(self):
        anon = Client(BASE)
        st, j, _ = anon.get("/api/dbx/example-motors/crm/leads", headers={"X-DB-Role": "gm"}); self.assertEqual(st, 200, j)
        self.assertTrue(j["leads"]); self.assertTrue(all(l["tag"] == "DEMO DATA" for l in j["leads"]))
        lid = j["leads"][0]["id"]; when = (datetime.datetime.now() + datetime.timedelta(days=1)).strftime("%Y-%m-%dT09:00")
        st, j, _ = anon.post("/api/dbx/example-motors/crm/schedule", {"lead_id": lid, "when": when, "type": "appointment"}, headers={"X-DB-Role": "gm"}); self.assertEqual(st, 201, j)
        self.assertEqual(j["crm"]["result"], "demo"); self.assertEqual(len(GOT), 0)
        other = Client(BASE)   # another browser's sandbox does not see it
        st, j, _ = other.get("/api/dbx/example-motors/crm/leads", headers={"X-DB-Role": "gm"}); self.assertEqual(len(j["upcoming"]), 0)

    def test_posts_draft_cadence_calendar_never_published(self):
        c, tid, _, _ = store()
        st, j, _ = c.get(f"/api/dbx/{tid}/posts"); self.assertEqual(st, 200, j)
        self.assertEqual({x["status"] for x in j["channels"]}, {"not_connected"}); self.assertIn("not connected", j["note"].lower())
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/draft", {"vin": "1TESTVIN0000000002", "channels": ["facebook", "gbp"]}); self.assertEqual(st, 201, j)
        p = j["post"]; self.assertEqual(p["status"], "draft"); self.assertEqual(p["unit"]["price"], 31990.0); self.assertEqual(p["unit"]["price_tag"], "ACTUAL")
        self.assertIn("$31,990", p["caption"]); self.assertEqual(p["publish"]["state"], "not_connected")
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/draft", {"vin": "NOPE", "channels": ["facebook"]}); self.assertEqual(st, 404, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/draft", {"vin": "1TESTVIN0000000002", "channels": ["myspace"]}); self.assertEqual(st, 400, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/{p['id']}/approve", {}); self.assertEqual(st, 200, j); self.assertEqual(j["post"]["status"], "ready")
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/cadence", {"mode": "weekly", "days": [0, 2, 4], "time": "10:00", "channels": ["facebook", "instagram"], "pick": "newest"}); self.assertEqual(st, 200, j)
        cad = [x for x in j["posts"] if x["source"] == "cadence"]
        self.assertGreaterEqual(len(cad), 5); self.assertTrue(all(x["status"] == "draft" for x in cad))
        self.assertTrue(all(datetime.datetime.fromisoformat(x["when"]).weekday() in (0, 2, 4) for x in cad))
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/cadence", {"mode": "weekly", "days": [], "time": "10:00", "channels": ["facebook"]}); self.assertEqual(st, 400, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/cadence/approve", {}); self.assertEqual(st, 200, j)
        self.assertTrue(all(x["status"] == "ready" for x in j["posts"] if x["source"] == "cadence"))
        self.assertNotIn("published", json.dumps([x["status"] for x in j["posts"]]))
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/{p['id']}/edit", {"caption": "New caption"}); self.assertEqual(j["post"]["status"], "draft")   # edits need re-approval
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/cadence", {"mode": "daily", "time": "25:00", "channels": ["x"]}); self.assertEqual(st, 400, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/posts/cadence/stop", {}); self.assertEqual(st, 200, j); self.assertIsNone(j["cadence"])

    def test_demo_posts_labeled_and_salesperson_cannot_approve(self):
        anon = Client(BASE); hd = {"X-DB-Role": "gm"}
        st, j, _ = anon.get("/api/pricing/example-motors/analysis", headers={"X-DB-Role": "manager"}); vin = j["rows"][0]["vin"]
        st, j, _ = anon.post("/api/dbx/example-motors/posts/draft", {"vin": vin, "channels": ["instagram"]}, headers=hd); self.assertEqual(st, 201, j)
        self.assertEqual(j["post"]["unit"]["price_tag"], "DEMO DATA"); pid = j["post"]["id"]
        st, j, _ = anon.post(f"/api/dbx/example-motors/posts/{pid}/approve", {}, headers={"X-DB-Role": "salesperson"}); self.assertEqual(st, 403, j)

    def test_connections_adf_test_and_vauto_file(self):
        c, tid, _, _ = store()
        st, j, _ = c.get(f"/api/dbx/{tid}/connections"); self.assertEqual(st, 200, j)
        P = {x["id"]: x for x in j["plugins"]}
        self.assertEqual(list(P), ["website", "vinsolutions", "tekion", "vauto"]); self.assertIn("not affiliated", j["trademark"])
        self.assertEqual(P["vinsolutions"]["state"], "not_connected"); self.assertEqual(P["vauto"]["state"], "not_connected")
        self.assertEqual(P["website"]["state"], "connected_site"); self.assertEqual(P["website"]["units"], 3)
        for k in ("vinsolutions", "tekion", "vauto"):
            self.assertEqual(P[k]["api"]["state"], "optional_later"); self.assertIn("partner approval", P[k]["api"]["label"])
        self.assertTrue(P["vinsolutions"]["setup"]["adf_url"].endswith("/adf"))
        for k in ("vinsolutions", "tekion"):
            st, j, _ = c.post(f"/api/dbx/{tid}/connections/{k}/test", {}); self.assertEqual(st, 200, j)
            self.assertTrue(j["test"]["is_test"]); self.assertEqual(db.one("SELECT is_test FROM leads WHERE id=?", (j["test"]["lead_id"],))["is_test"], 1)
            self.assertEqual({x["id"]: x for x in j["connections"]["plugins"]}[k]["state"], "connected_adf")
        csv = "Stock #,VIN,Year,Make,Model,Series,Odometer,Price,Unit Cost,Age\nT101,1TESTVIN0000000002,2026,Chevrolet,Equinox,RS,5,31990,29100,12\nZZ9,1NOTONSITE0000009,2025,Chevrolet,Trax,LS,10,20990,19000,40\n"
        st, j, _ = c.post(f"/api/dbx/{tid}/connections/vauto/import", {"csv": csv}); self.assertEqual(st, 200, j)
        self.assertEqual(j["mode"], "merge"); self.assertEqual(j["matched"], 1); self.assertEqual(j["unmatched"], 1); self.assertEqual(j["costs_imported"], 1)
        self.assertEqual({x["id"]: x for x in j["connections"]["plugins"]}["vauto"]["state"], "connected_file")
        # a store with no website inventory: the vAuto file becomes the inventory
        c2 = Client(BASE); st, j2, _ = c2.signup(f"v{time.time_ns()}@m.example", "File Motors"); tid2 = j2["tenant_id"]
        st, j, _ = c2.post(f"/api/dbx/{tid2}/connections/vauto/import", {"csv": csv}); self.assertEqual(st, 200, j); self.assertEqual(j["mode"], "inventory"); self.assertEqual(j["units"], 2)
        P2 = {x["id"]: x for x in j["connections"]["plugins"]}; self.assertEqual(P2["website"]["state"], "connected_file"); self.assertEqual(P2["vauto"]["state"], "connected_file")
        st, a, _ = c2.get(f"/api/pricing/{tid2}/analysis"); self.assertEqual(len(a["rows"]), 2)
        anon = Client(BASE)
        st, j, _ = anon.get("/api/dbx/example-motors/connections", headers={"X-DB-Role": "gm"}); self.assertEqual(st, 200, j)
        self.assertTrue(all(x["state"] == "demo" for x in j["plugins"]))
        st, j, _ = anon.post("/api/dbx/example-motors/connections/vinsolutions/test", {}, headers={"X-DB-Role": "gm"}); self.assertEqual(st, 403, j)

if __name__ == "__main__":
    unittest.main()
