"""Self-serve competitive pricing for a fresh signed-up store: add own site / rivals in the UI API, per-site status with reasons,
market table from synced files, check-rivals guards, tenant isolation. Isolated temp dir; no network; nothing is sent."""
import unittest, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
from harness import Client, security, engine

HTTPD, BASE = H.start_server()

def fresh(store="Fresh Motors"):
    c = Client(BASE)
    st, j, _ = c.signup(f"r{time.time_ns()}@m.example", store, competitors=[])
    assert st == 201, (st, j)
    return c, j["tenant_id"]

def comp_doc(tid, cid, units, errors=None, status="ok", platform="dealeron"):
    d = engine.tenant_dir(tid)
    engine.atomic_write(os.path.join(d, "competitors", cid + ".json"), {"store": {"name": cid, "website_url": "https://www.rival.example/", "platform": platform},
        "captured_at": "2026-09-29T12:05:00-05:00", "status": status, "stale": False, "errors": errors or [],
        "counts": {"total": len(units), "new": len(units), "used": 0, "with_price": len(units)}, "units": units})

class Rivals(unittest.TestCase):
    def setUp(self): security.LIMITER.reset_all()

    def test_fresh_store_add_rival_status_and_market(self):
        c, tid = fresh()
        st, j, _ = c.get(f"/api/dbx/{tid}/connect/sites"); self.assertEqual(st, 200, j)
        self.assertEqual(j["rivals"], []); self.assertEqual(j["own"]["status"], "never_synced")
        st, j, _ = c.post(f"/api/engine/{tid}/check-rivals", {}); self.assertEqual(st, 409, j); self.assertIn("No rival sites", j["error"])
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": "www.valleychevy.example", "name": "Valley Chevrolet"}); self.assertEqual(st, 201, j)
        cid = j["rival"]["id"]; self.assertEqual(j["rival"]["website_url"], "https://www.valleychevy.example/")
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": "https://www.valleychevy.example/new-inventory"}); self.assertEqual(st, 409, j)   # same site
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": "https://www.testmotors.example"}); self.assertEqual(st, 400, j)              # own site
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": "", "bogus": 1}); self.assertEqual(st, 400, j)
        cfg = engine.load_config(tid); self.assertEqual([x["id"] for x in cfg["competitors"]], [cid])
        # simulate a finished sync (fixture files only) and check the market table + per-site status
        H.write_inventory(tid, [H.unit(price=22019.0)])
        ru = H.unit(vin="1RIVALVIN00000001", stock="R1", price=21500.0); ru["msrp"] = 23519.0
        comp_doc(tid, cid, [ru], errors=["partial: only first 60 of 80 detail pages fetched (page budget)"], status="partial")
        engine.atomic_write(os.path.join(engine.tenant_dir(tid), "status.json"), {"status": "partial", "last_run_finished": "2026-09-29T12:06:00-05:00",
            "stores": {"own": {"status": "ok", "platform": "dealeron", "errors": []}, cid: {"status": "partial", "platform": "dealeron", "errors": ["partial: only first 60 of 80 detail pages fetched (page budget)"]}}})
        st, j, _ = c.get(f"/api/dbx/{tid}/connect/sites"); self.assertEqual(st, 200, j)
        r = j["rivals"][0]; self.assertEqual(r["status"], "partial"); self.assertEqual(r["units"], 1); self.assertTrue(any("Partial read" in x for x in r["reasons"]))
        st, a, _ = c.get(f"/api/pricing/{tid}/analysis"); self.assertEqual(st, 200, a)
        row = a["rows"][0]; self.assertEqual(row["position"], "higher"); self.assertIn(cid, [x["cid"] for x in row["comps"]])
        st, ov, _ = c.get(f"/api/dbx/{tid}/connect"); self.assertEqual(st, 200); self.assertEqual(ov["sites"]["rivals"][0]["id"], cid)
        # remove
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/rivals/{cid}/remove", {}); self.assertEqual(st, 200, j)
        self.assertFalse(os.path.exists(os.path.join(engine.tenant_dir(tid), "competitors", cid + ".json")))
        self.assertEqual(engine.load_config(tid)["competitors"], [])

    def test_limit_isolation_auth_and_demo(self):
        c, tid = fresh(); o, otid = fresh("Other Motors")
        for i in range(5):
            st, j, _ = c.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": f"https://www.r{i}.example"}); self.assertEqual(st, 201, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": "https://www.r9.example"}); self.assertEqual(st, 409, j)
        st, j, _ = o.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": "https://www.x.example"}); self.assertIn(st, (401, 403, 404), j)
        st, j, _ = o.get(f"/api/dbx/{tid}/connect/sites"); self.assertIn(st, (401, 403, 404), j)
        self.assertEqual(engine.load_config(otid)["competitors"], [])
        anon = Client(BASE)
        st, j, _ = anon.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": "https://www.y.example"}); self.assertIn(st, (401, 403, 404))
        st, j, _ = anon.post("/api/dbx/example-motors/connect/rivals", {"website_url": "https://www.y.example"}, headers={"X-DB-Role": "gm"}); self.assertEqual(st, 403, j)
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": "https://www.r4.example"}, csrf=False); self.assertEqual(st, 403)   # CSRF required

    def test_check_rivals_disabled_sync_and_own_site_change(self):
        c, tid = fresh()
        c.post(f"/api/dbx/{tid}/connect/rivals", {"website_url": "https://www.rival.example"})
        st, j, _ = c.post(f"/api/engine/{tid}/check-rivals", {}); self.assertEqual(st, 503, j)     # tests run with DEALERBOT_SYNC_DISABLED=1
        st, j, _ = c.post(f"/api/dbx/{tid}/connect/sites", {"urls": ["www.newsite.example", "https://used.newsite.example"], "feed_url": ""}); self.assertEqual(st, 200, j)
        self.assertEqual(engine.load_config(tid)["website_url"], "https://www.newsite.example/")
        self.assertEqual(j["extra_sites"], ["https://used.newsite.example"])

    def test_explain_reasons(self):
        from dealerbot.dbx import rivals as RV
        self.assertIn("robots.txt", RV.explain("blocked", ["blocked: robots.txt disallows /inventory"], "generic")[0])
        self.assertIn("Supported", RV.explain("needs_feed", ["no vehicle detail URLs found in sitemap"], "generic")[0])
        self.assertIn("Could not reach", RV.explain("error", ["fetch error: HTTP 503"], None)[0])

if __name__ == "__main__":
    unittest.main()
