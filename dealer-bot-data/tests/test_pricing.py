"""Pricing module tests (stdlib unittest, isolated temp dirs, no network, nothing sent).
Run: python3 -m unittest tests.test_pricing -v   (from /workspace/dealer-bot-data)"""
import os, sys, json, tempfile, unittest, datetime, io, threading, http.server, urllib.request, urllib.error, functools, socket
TMP = tempfile.mkdtemp(prefix="pricing-test-")
os.environ.update(DEALERBOT_TENANTS_DIR=os.path.join(TMP, "tenants"), DEALERBOT_PRICING_STATE=os.path.join(TMP, "state"),
                  DEALERBOT_DB=os.path.join(TMP, "t.db"), DEALERBOT_DATA_DIR=TMP, DEALERBOT_JOBS_DIR=os.path.join(TMP, "jobs"), DEALERBOT_SCHEDULER="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dealerbot.pricing import analysis as A, settings as S, actions as ACT, events as EV, briefing as BR, store, api as papi, leads_src

NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
def STK(year=2026, model="Trax", trim="LT", options=(("LT CONVENIENCE PACKAGE", 595.0),), msrp=25000):
    """A parsed window sticker as an inventory feed would carry it (tests only)."""
    return {"ok": True, "title": f"{year} {model.upper()} {trim.upper()}", "engine": "1.2L TURBO", "transmission": "6-SPEED AUTOMATIC", "exterior": "RED",
            "base_msrp": (msrp or 0) - sum(p for _, p in options), "total_options": sum(p for _, p in options), "rpo": [],
            "lines": [{"text": t, "price": p, "kind": "option", "includes": []} for t, p in options]}
def U(vin, cond="new", year=2026, make="Chevrolet", model="Trax", trim="LT", msrp=25000, price=24000, miles=5, **kw):
    u = dict(vin=vin, stock_number="S" + vin[-4:], condition=cond, certified=False, year=year, make=make, model=model, trim=trim, name=f"{year} {make} {model} {trim}",
             body="SUV", exterior_color="Red", engine="1.2L Turbo", mileage=miles, msrp=msrp, dealer_price=price, advertised_price_with_fees=price,
             advertised_headline_price=price, fees_included=[], rebates_included=[], conditional_offers=[], conditional_total=0, call_for_price=False,
             status="In Stock", in_transit=False, inventory_date="2026/09/01", detail_url="https://x.example/" + vin, photo_url="https://x.example/p.jpg",
             captured_at=NOW, first_seen_at=NOW, last_changed_at=NOW, price_history=[], sticker=STK(year, model, trim, msrp=msrp))
    u.update(kw); return u
def write_tenant(tid, own, comp, public=True, private=False, comp2=None):
    d = os.path.join(TMP, "tenants", tid); os.makedirs(os.path.join(d, "competitors"), exist_ok=True)
    comps = [{"id": "rival", "name": "Rival Chevrolet", "website_url": "https://rival.example/"}] + ([{"id": "rival2", "name": "Rival Two", "website_url": "https://rival2.example/"}] if comp2 is not None else [])
    json.dump({"id": tid, "store_name": "Test Motors", "website_url": "https://t.example/", "brands": ["Chevrolet"], "competitors": comps, "public": public, "private": private}, open(d + "/config.json", "w"))
    doc = lambda us: {"store": {"name": "x", "platform": "dealeron"}, "captured_at": NOW, "status": "ok", "counts": {}, "changes": {}, "errors": [], "stale": False, "units": us}
    json.dump(doc(own), open(d + "/inventory.json", "w")); json.dump(doc(comp), open(d + "/competitors/rival.json", "w"))
    if comp2 is not None: json.dump(doc(comp2), open(d + "/competitors/rival2.json", "w"))

def row(a, vin): return next(r for r in a["rows"] if r["vin"] == vin)

class Matching(unittest.TestCase):
    def test_like_for_like_and_gap_sign(self):
        write_tenant("t-lfl", [U("A" * 17, price=25000)], [U("B" * 17, price=24000)])
        r = row(A.analyze("t-lfl"), "A" * 17); c = r["comps"][0]
        self.assertEqual(c["state"], "compared"); self.assertTrue(c["lfl"]); self.assertEqual(c["match_type"], "exact_sticker"); self.assertEqual(r["gap"], -1000)
        self.assertEqual(c["sticker"]["label"], "Exact sticker match")
        self.assertEqual(r["position"], "higher"); self.assertEqual(r["confidence"], "high")
    def test_different_sticker_is_not_comparable_no_gap_no_suggestion(self):
        rival = U("B" * 17, msrp=26000, price=23000, sticker=STK(options=(("LT CONVENIENCE PACKAGE", 595.0), ("SUNROOF PACKAGE", 895.0)), msrp=26000))
        write_tenant("t-msrp", [U("A" * 17, msrp=25000, price=25000)], [rival])
        r = row(A.analyze("t-msrp"), "A" * 17); c = r["comps"][0]
        self.assertEqual(c["state"], "not_comparable"); self.assertEqual(r["position"], "not_comparable"); self.assertIsNone(r["gap"]); self.assertIsNone(r["opp"])
        self.assertEqual(r["rec"]["action"], "none"); self.assertIn("Not a match", r["rec"]["reasoning"][0])
        self.assertEqual(c["sticker"]["label"], "Not a match — 1 option line differ"); self.assertEqual(c["sticker"]["only_rival"][0]["text"], "SUNROOF PACKAGE")
        self.assertEqual(c["sticker"]["only_rival"][0]["price"], 895.0); self.assertEqual(c["raw_gap"], -2000)
        # no MSRP normalization anywhere
        self.assertFalse(any(f["code"] == "msrp_diff" for f in c["flags"]))
    def test_missing_sticker_cannot_verify(self):
        write_tenant("t-nostk", [U("A" * 17, price=25000, sticker=None)], [U("B" * 17, price=23000)])
        r = row(A.analyze("t-nostk"), "A" * 17)
        self.assertEqual(r["position"], "unverified"); self.assertIsNone(r["gap"]); self.assertEqual(r["comps"][0]["label"], "No sticker — can't verify")
        self.assertEqual(r["rec"]["action"], "none")
    def test_picks_exact_match_over_cheaper_non_match(self):
        cheap_diff = U("C" * 17, price=21000, sticker=STK(options=(("SUNROOF PACKAGE", 895.0),)))
        write_tenant("t-pick", [U("A" * 17, price=25000)], [cheap_diff, U("B" * 17, price=24500)])
        r = row(A.analyze("t-pick"), "A" * 17); c = r["comps"][0]
        self.assertEqual(c["ref"]["vin"], "B" * 17); self.assertEqual(r["gap"], -500); self.assertEqual(c["n_exact"], 1); self.assertEqual(c["n_candidates"], 2)
    def test_call_for_price_excluded_and_labeled(self):
        write_tenant("t-cfp", [U("A" * 17, price=25000)], [U("B" * 17, price=None, advertised_price_with_fees=None, advertised_headline_price=None, call_for_price=True)])
        r = row(A.analyze("t-cfp"), "A" * 17)
        self.assertEqual(r["comps"][0]["state"], "comp_no_price"); self.assertIsNone(r["gap"]); self.assertEqual(r["rec"]["action"], "none")
    def test_own_call_for_price(self):
        write_tenant("t-cfp2", [U("A" * 17, price=None, advertised_price_with_fees=None, advertised_headline_price=None, call_for_price=True)], [U("B" * 17)])
        r = row(A.analyze("t-cfp2"), "A" * 17); self.assertEqual(r["position"], "no_price"); self.assertTrue(any(f["code"] == "call_for_price" for f in r["flags"]))
    def test_above_msrp_flagged(self):
        write_tenant("t-am", [U("A" * 17, msrp=25000, price=26500)], [U("B" * 17, msrp=25000, price=27500)])
        r = row(A.analyze("t-am"), "A" * 17)
        self.assertTrue(any(f["code"] == "own_above_msrp" for f in r["flags"])); self.assertTrue(any(f["code"] == "comp_above_msrp" for f in r["comps"][0]["flags"]))
    def test_rebates_labeled_when_differ(self):
        write_tenant("t-rb", [U("A" * 17, price=24000, rebates_included=[{"name": "Bonus Cash", "amount": -1000}])], [U("B" * 17, price=24500)])
        c = row(A.analyze("t-rb"), "A" * 17)["comps"][0]; self.assertTrue(any(f["code"] == "rebates_differ" for f in c["flags"]))
    def test_conditional_offers_never_in_price(self):
        u = U("A" * 17, price=24000, conditional_total=1500, conditional_offers=[{"name": "GM Military Offer", "amount": -1500}])
        write_tenant("t-co", [u], [U("B" * 17, price=24000)]); r = row(A.analyze("t-co"), "A" * 17); self.assertEqual(r["price"], 24000); self.assertEqual(r["conditional"], 1500)
    def test_used_requires_mileage_band_and_is_labeled_looser(self):
        own = [U("A" * 17, cond="used", miles=12000, msrp=None, price=20000)]
        comp = [U("B" * 17, cond="used", miles=13000, msrp=None, price=19000), U("C" * 17, cond="used", miles=60000, msrp=None, price=15000)]
        write_tenant("t-used", own, comp); r = row(A.analyze("t-used"), "A" * 17); c = r["comps"][0]
        self.assertEqual(c["ref"]["vin"], "B" * 17); self.assertEqual(c["match_type"], "looser"); self.assertTrue(any(f["code"] == "used_looser" for f in c["flags"])); self.assertNotEqual(c["confidence"], "high")
    def test_used_no_match_when_band_differs(self):
        write_tenant("t-used2", [U("A" * 17, cond="used", miles=2000, msrp=None)], [U("B" * 17, cond="used", miles=90000, msrp=None)])
        self.assertEqual(row(A.analyze("t-used2"), "A" * 17)["comps"][0]["state"], "no_match")
    def test_new_and_used_never_cross(self):
        write_tenant("t-x", [U("A" * 17, cond="new")], [U("B" * 17, cond="used", msrp=None)]); self.assertEqual(row(A.analyze("t-x"), "A" * 17)["comps"][0]["state"], "no_match")
    def test_package_code_trim_is_flagged_not_silent(self):
        # listing trim labels differ by a package code, but the window stickers are identical -> compared, still flagged
        write_tenant("t-trim", [U("A" * 17, trim="LT (2FL)", sticker=STK(trim="LT"))], [U("B" * 17, trim="LT")]); c = row(A.analyze("t-trim"), "A" * 17)["comps"][0]
        self.assertEqual(c["state"], "compared"); self.assertTrue(any(f["code"] == "trim_label" for f in c["flags"])); self.assertNotEqual(c["confidence"], "high")
        # labels that print a different trim are never a match
        write_tenant("t-trim2", [U("A" * 17, trim="LT (2FL)")], [U("B" * 17, trim="LT")]); c = row(A.analyze("t-trim2"), "A" * 17)["comps"][0]
        self.assertEqual(c["state"], "not_comparable"); self.assertEqual(c["sticker"]["status"], "trim_differs")
    def test_multiple_competitors_cheapest_and_lower_side(self):
        write_tenant("t-multi", [U("A" * 17, price=25000)], [U("B" * 17, price=26000)], comp2=[U("C" * 17, price=24000)])
        r = row(A.analyze("t-multi"), "A" * 17); self.assertEqual(r["cheapest"]["name"], "Rival Two"); self.assertEqual(r["gap"], -1000); self.assertEqual(len(r["comps"]), 2)
    def test_lower_side_room_to_raise(self):
        write_tenant("t-room", [U("A" * 17, price=23000)], [U("B" * 17, price=25000)]); r = row(A.analyze("t-room"), "A" * 17)
        self.assertEqual(r["position"], "lower"); self.assertEqual(r["rec"]["action"], "raise"); self.assertGreater(r["rec"]["target"], 23000); self.assertLess(r["rec"]["target"], 25000)
    def test_no_hardcoded_stores(self):
        src = "".join(open(os.path.join(os.path.dirname(A.__file__), f)).read() for f in ("analysis.py", "actions.py", "briefing.py", "events.py", "api.py"))
        for bad in ("Stevens Creek", "Fremont", "stevenscreek", "chevroletoffremont"): self.assertNotIn(bad, src)

class Margin(unittest.TestCase):
    def setUp(self): write_tenant("t-m", [U("A" * 17, price=25000, msrp=27000)], [U("B" * 17, price=23000, msrp=27000)])
    def test_no_cost_no_margin(self):
        r = row(A.analyze("t-m"), "A" * 17); self.assertIsNone(r["cost"]["eff_cost"]); self.assertIsNone(r["cost"]["gross_now"]); self.assertIsNone(r["rec"]["margin"])
        self.assertIn("No costs entered", A.analyze("t-m")["summary"]["margin"]["note"])
    def test_entered_cost_gross(self):
        r = row(A.analyze("t-m", None, {"A" * 17: {"cost": 22000, "holdback": 500}}), "A" * 17)
        self.assertEqual(r["cost"]["gross_now"], 3500); self.assertEqual(r["cost"]["source"], "entered"); self.assertEqual(r["rec"]["margin"]["gross_after"], r["rec"]["target"] - 21500)
    def test_assumption_is_labeled(self):
        r = row(A.analyze("t-m", {"default_cost_pct_of_msrp": 90}), "A" * 17); self.assertEqual(r["cost"]["source"], "assumed"); self.assertIn("assumed", r["rec"]["margin"]["basis"])
    def test_unit_floor_guardrail_limits_drop(self):
        r = row(A.analyze("t-m", None, {"A" * 17: {"floor": 24500}}), "A" * 17); self.assertEqual(r["rec"]["target"], 24500); self.assertTrue(any("floor" in g.lower() for g in r["rec"]["guardrails"]))
    def test_floor_above_price_blocks_drop(self):
        r = row(A.analyze("t-m", None, {"A" * 17: {"floor": 26000}}), "A" * 17); self.assertEqual(r["rec"]["action"], "hold"); self.assertEqual(r["rec"]["blocked_by"], "floor"); self.assertIsNone(r["rec"]["target"])
    def test_max_step_guardrail(self):
        r = row(A.analyze("t-m", {"max_step_pct": 1, "split_above_pct": 30}), "A" * 17); self.assertGreaterEqual(r["rec"]["target"], 25000 * 0.99 - 1)
    def test_under_cost_warning(self):
        r = row(A.analyze("t-m", None, {"A" * 17: {"cost": 24900}}), "A" * 17); self.assertTrue(any("under cost" in g for g in r["rec"]["guardrails"]))
    def test_aged_unit_prefers_match(self):
        write_tenant("t-aged", [U("A" * 17, price=25000, inventory_date="2025/01/01")], [U("B" * 17, price=22000)])
        r = row(A.analyze("t-aged"), "A" * 17); self.assertEqual(r["rec"]["action"], "match"); self.assertTrue(any("Aged" in x for x in r["rec"]["reasoning"]))
    def test_big_gap_splits(self):
        write_tenant("t-big", [U("A" * 17, price=25000)], [U("B" * 17, price=22000)]); self.assertEqual(row(A.analyze("t-big"), "A" * 17)["rec"]["action"], "split")
    def test_small_gap_matches_and_tiny_gap_holds(self):
        write_tenant("t-sm", [U("A" * 17, price=25000)], [U("B" * 17, price=24500)]); self.assertEqual(row(A.analyze("t-sm"), "A" * 17)["rec"]["action"], "match")
        write_tenant("t-tiny", [U("A" * 17, price=25000)], [U("B" * 17, price=24950)]); self.assertEqual(row(A.analyze("t-tiny"), "A" * 17)["rec"]["action"], "hold")

class Settings(unittest.TestCase):
    def test_validation(self):
        c, e = S.validate({"tolerance_abs": "300", "bogus": 1, "max_step_pct": 999, "floor_pct_of_msrp": ""}); self.assertEqual(c["tolerance_abs"], 300); self.assertEqual(len(e), 2)
        self.assertIsNone(c["floor_pct_of_msrp"])
        self.assertTrue(S.validate({"tolerance_abs": "nan"})[1]); self.assertTrue(S.validate({"tolerance_abs": "abc"})[1])
    def test_cost_defaults_are_blank(self):
        for k in ("default_cost_pct_of_msrp", "holdback_pct_of_msrp", "floor_pct_of_msrp", "min_gross"): self.assertIsNone(S.DEFAULTS[k])

class ActionsAndEvents(unittest.TestCase):
    def setUp(self):
        write_tenant("t-a", [U("A" * 17, price=25000)], [U("B" * 17, price=23000)])
        self.sc = store.Scope("t-a", os.urandom(12).hex(), public=True).ensure()
        self.a = A.analyze("t-a"); self.row = row(self.a, "A" * 17)
        self.leads = [{"id": "l1", "first": "Alex", "last": "E", "email": "alex@example.com", "vehicle": {"vin": "A" * 17}, "status": "open", "origin": "test"},
                      {"id": "l2", "first": "Sam", "last": "E", "email": "sam@example.com", "vehicle": {"model": "Trax", "year": "2026"}, "status": "open", "origin": "test"},
                      {"id": "l3", "first": "Stop", "last": "E", "email": "stop@example.com", "vehicle": {"vin": "A" * 17}, "status": "open", "stopped": "opt-out", "origin": "test"}]
    def test_create_is_pending_only_and_skips_opted_out(self):
        made = ACT.create_for_unit(self.sc, "me", self.row, "Test Motors", "t-a", self.leads)
        self.assertEqual({m["kind"] for m in made}, {"reprice", "lead_match"}); self.assertTrue(all(m["status"] == "pending" for m in made))
        self.assertNotIn("stop@example.com", json.dumps(made)); self.assertTrue(all("not sent" in (m.get("delivery") or "not sent") or "none" in m["delivery"] for m in made))
        self.assertTrue(any("unsubscribe" in m["body"].lower() for m in made if m["kind"] == "lead_match"))
    def test_dependency_and_approval_logs_value_and_audit(self):
        made = ACT.create_for_unit(self.sc, "me", self.row, "Test Motors", "t-a", self.leads, kinds=["reprice", "lead_match", "lead_followup"])
        lm = next(m for m in made if m["kind"] == "lead_match"); rp = next(m for m in made if m["kind"] == "reprice")
        with self.assertRaises(ValueError): ACT.approve(self.sc, "me", lm["id"])
        ACT.approve(self.sc, "me", rp["id"]); v = ACT.value_log(self.sc, "t-a", self.a["rows"], [])
        self.assertEqual(len(v), 1); self.assertEqual(v[0]["outcomes"], []); self.assertEqual(v[0]["from"], 25000)
        ACT.approve(self.sc, "me", lm["id"]); self.assertEqual(ACT._load(self.sc)[lm["id"]]["handoff"]["state"], "not_sent")
        acts = [x["action"] for x in ACT.audit_list(self.sc)]; self.assertIn("action.approved", acts); self.assertIn("value.logged", acts)
        with self.assertRaises(ValueError): ACT.approve(self.sc, "me", rp["id"])
    def test_no_send_code_paths(self):
        src = "".join(open(os.path.join(os.path.dirname(A.__file__), f)).read() for f in os.listdir(os.path.dirname(A.__file__)) if f.endswith(".py") and not f.startswith("serve_test"))
        for bad in ("smtplib", "sendmail", "twilio", "requests.post", "urllib.request.urlopen", "http.client", "socket.create_connection", "deliver("): self.assertNotIn(bad, src)
    def test_hold_or_none_has_no_drafts(self):
        write_tenant("t-h", [U("A" * 17, price=25000)], [U("B" * 17, price=24980)]); r = row(A.analyze("t-h"), "A" * 17)
        with self.assertRaises(ValueError): ACT.create_for_unit(self.sc, "me", r, "T", "t-h", [])
    def test_raise_creates_no_customer_messages(self):
        write_tenant("t-r", [U("A" * 17, price=23000)], [U("B" * 17, price=26000)]); r = row(A.analyze("t-r"), "A" * 17)
        made = ACT.create_for_unit(self.sc, "me", r, "T", "t-r", self.leads, kinds=["reprice", "lead_match", "lead_followup"]); self.assertEqual([m["kind"] for m in made], ["reprice"])
    def test_supersede_previous_pending(self):
        ACT.create_for_unit(self.sc, "me", self.row, "T", "t-a", [], kinds=["reprice"]); ACT.create_for_unit(self.sc, "me", self.row, "T", "t-a", [], kinds=["reprice"])
        st = [a["status"] for a in ACT._load(self.sc).values()]; self.assertEqual(sorted(st), ["pending", "superseded"])
    def test_edit_reject_rules(self):
        m = ACT.create_for_unit(self.sc, "me", self.row, "T", "t-a", [], kinds=["reprice"])[0]
        ACT.edit(self.sc, "me", m["id"], body="new text"); ACT.reject(self.sc, "me", m["id"], "no")
        with self.assertRaises(ValueError): ACT.edit(self.sc, "me", m["id"], body="x")
        with self.assertRaises(ValueError): ACT.edit(self.sc, "me", "a_x", body="x") if False else ACT.approve(self.sc, "me", m["id"])
    def test_value_log_never_claims_sale_from_absence(self):
        m = ACT.create_for_unit(self.sc, "me", self.row, "T", "t-a", [], kinds=["reprice"])[0]; ACT.approve(self.sc, "me", m["id"])
        v = ACT.value_log(self.sc, "t-a", [], [])[0]; self.assertEqual(v["outcomes"][0]["kind"], "unlisted"); self.assertIn("not confirmed as a sale", v["outcomes"][0]["text"])
    def test_events_noise_threshold_and_diff(self):
        own = [U("A" * 17, price=25000)]; write_tenant("t-e", own, [U("B" * 17, price=23000)]); EV.ingest("t-e")
        write_tenant("t-e", [U("A" * 17, price=25122)], [U("B" * 17, price=21500, captured_at=NOW)])
        for p in ("inventory.json", "competitors/rival.json"):
            f = os.path.join(TMP, "tenants", "t-e", p); d = json.load(open(f)); d["captured_at"] = (datetime.datetime.now().astimezone() + datetime.timedelta(minutes=5)).isoformat(timespec="seconds"); json.dump(d, open(f, "w"))
        new = EV.ingest("t-e"); k = {(e["store_id"], e["kind"], e["threshold_pass"]) for e in new}
        self.assertIn(("own", "price_rise", False), k); self.assertIn(("rival", "price_drop", True), k)
        a = A.analyze("t-e"); trig = BR.triggers(a, EV.read_events("t-e"), set(), a["settings"])
        self.assertTrue(any(t["kind"] == "competitor_drop" for t in trig)); self.assertFalse(any(t["kind"] == "own_change" for t in trig))
        self.assertEqual(EV.ingest("t-e"), [])
    def test_empty_read_is_not_mass_removal(self):
        write_tenant("t-er", [U("A" * 17)], [U("B" * 17)]); EV.ingest("t-er")
        f = os.path.join(TMP, "tenants", "t-er", "competitors/rival.json"); d = json.load(open(f)); d["units"] = []; d["captured_at"] = "2099-01-01T00:00:00-05:00"; json.dump(d, open(f, "w"))
        self.assertFalse([e for e in EV.ingest("t-er") if e["kind"] == "removed"])
    def test_freshness_states(self):
        write_tenant("t-f", [U("A" * 17)], [U("B" * 17)])
        f = os.path.join(TMP, "tenants", "t-f", "competitors/rival.json"); d = json.load(open(f)); d["captured_at"] = (datetime.datetime.now().astimezone() - datetime.timedelta(hours=20)).isoformat(); json.dump(d, open(f, "w"))
        a = A.analyze("t-f"); self.assertEqual(a["summary"]["freshness"]["state"], "very_stale"); self.assertTrue(BR.build(a, [], set())["problems"])

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
class H(http.server.BaseHTTPRequestHandler):
    def client_ip(self): return "127.0.0.1"
    def log_message(self, *a): pass
    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        if not papi.handle(self, "GET", u.path, urllib.parse.parse_qs(u.query)): self.send_error(404)
    def do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        if not papi.handle(self, "POST", u.path, urllib.parse.parse_qs(u.query)): self.send_error(404)
import urllib.parse
class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        write_tenant("t-api", [U("A" * 17, price=25000), U("C" * 17, model="Equinox", price=31000, sticker=None)], [U("B" * 17, price=23000), U("D" * 17, model="Equinox", price=29000)]); write_tenant("t-priv", [U("A" * 17, price=25000)], [U("B" * 17, price=23000)], public=False, private=True)
        cls.port = free_port(); cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", cls.port), H); threading.Thread(target=cls.srv.serve_forever, daemon=True).start(); cls.base = f"http://127.0.0.1:{cls.port}"
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def req(self, method, path, body=None, cookie=None, origin=True, ctype="application/json", raw=None):
        h = {"Host": f"127.0.0.1:{self.port}"}
        if cookie: h["Cookie"] = cookie
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if data is not None: h["Content-Type"] = ctype
        if origin and method == "POST": h["Origin"] = self.base
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(r) as x: return x.status, json.loads(x.read() or b"{}"), x.headers
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}"), e.headers
    def test_sandbox_isolation(self):
        c, j, h = self.req("GET", "/api/pricing/t-api/analysis"); self.assertEqual(c, 200); ck1 = h["Set-Cookie"].split(";")[0]
        self.assertEqual(self.req("POST", "/api/pricing/t-api/costs", {"vin": "A" * 17, "cost": 20000}, ck1)[0], 200)
        ck2 = "dbps=" + "b" * 24
        r1 = next(r for r in self.req("GET", "/api/pricing/t-api/analysis", cookie=ck1)[1]["rows"]); r2 = next(r for r in self.req("GET", "/api/pricing/t-api/analysis", cookie=ck2)[1]["rows"])
        self.assertEqual(r1["cost"]["cost"], 20000); self.assertIsNone(r2["cost"]["cost"])
    def test_csrf_and_content_type_and_validation(self):
        ck = "dbps=" + "c" * 24
        self.assertEqual(self.req("POST", "/api/pricing/t-api/costs", {"vin": "A" * 17, "cost": 1}, ck, origin=False)[0], 403)
        self.assertEqual(self.req("POST", "/api/pricing/t-api/costs", None, ck, ctype="text/plain", raw=b"x")[0], 415)
        self.assertEqual(self.req("POST", "/api/pricing/t-api/costs", {"vin": "A" * 17, "cost": "abc"}, ck)[0], 400)
        self.assertEqual(self.req("POST", "/api/pricing/t-api/costs", {"vin": "A" * 17, "cost": -5}, ck)[0], 400)
        self.assertEqual(self.req("POST", "/api/pricing/t-api/costs", {"vin": "Z" * 17, "cost": 5}, ck)[0], 404)
        self.assertEqual(self.req("POST", "/api/pricing/t-api/costs", None, ck, ctype="application/json", raw=b"{bad")[0], 400)
        self.assertEqual(self.req("POST", "/api/pricing/t-api/settings", {"settings": {"max_step_pct": 500}}, ck)[0], 400)
    def test_bad_tenant_and_traversal(self):
        for p in ("/api/pricing/nope/analysis", "/api/pricing/..%2f..%2fetc/analysis", "/api/pricing/T/analysis", "/api/pricing/t-api/../../x"):
            self.assertIn(self.req("GET", p)[0], (404, 400))
    def test_private_tenant_requires_account_session(self):
        c, j, _ = self.req("GET", "/api/pricing/t-priv/analysis"); self.assertIn(c, (401, 404)); self.assertNotIn("rows", j)
    def test_full_flow_never_sends(self):
        ck = "dbps=" + "d" * 24
        c, j, _ = self.req("POST", "/api/pricing/t-api/leads", {"first": "Alex", "email": "alex@example.com", "vehicle": {"vin": "A" * 17}}, ck); self.assertEqual(c, 201)
        c, j, _ = self.req("POST", "/api/pricing/t-api/actions/create", {"vin": "A" * 17}, ck); self.assertEqual(c, 201); ids = {x["kind"]: x["id"] for x in j["created"]}
        self.assertIn("nothing was sent", j["note"].lower()); self.assertEqual(self.req("POST", f"/api/pricing/t-api/actions/{ids['lead_match']}/approve", {}, ck)[0], 409)
        self.assertEqual(self.req("POST", f"/api/pricing/t-api/actions/{ids['reprice']}/approve", {}, ck)[0], 200)
        c, j, _ = self.req("GET", "/api/pricing/t-api/value", cookie=ck); self.assertEqual(j["summary"]["accepted_changes"], 1); self.assertEqual(j["summary"]["sold_recorded"], 0)
        c, j, _ = self.req("GET", "/api/pricing/t-api/value", cookie="dbps=" + "e" * 24); self.assertEqual(j["entries"], []); self.assertIn("No accepted price changes", j["empty_note"])
    def test_no_shopper_followups_without_exact_sticker_match(self):
        ck = "dbps=" + "g" * 24
        row = next(r for r in self.req("GET", "/api/pricing/t-api/analysis", cookie=ck)[1]["rows"] if r["vin"] == "C" * 17)
        self.assertNotIn(row["position"], ("higher", "lower", "at_market"))
        c, j, _ = self.req("POST", "/api/pricing/t-api/actions/create", {"vin": "C" * 17, "kinds": ["reprice", "lead_match"]}, ck); self.assertEqual(c, 409)
        self.assertIn("window sticker", j["error"])
        c, j, _ = self.req("POST", "/api/pricing/t-api/actions/create", {"vin": "C" * 17, "price": "30500"}, ck)
        if c == 201: self.assertEqual({x["kind"] for x in j["created"]}, {"reprice"})
    def test_role_gate_and_csv_import(self):
        ck = "dbps=" + "f" * 24
        h = {"Host": f"127.0.0.1:{self.port}", "Origin": self.base, "Content-Type": "application/json", "Cookie": ck, "X-DB-Role": "salesperson"}
        r = urllib.request.Request(self.base + "/api/pricing/t-api/costs", data=b'{"vin":"' + b"A" * 17 + b'","cost":5}', headers=h, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as cm: urllib.request.urlopen(r)
        self.assertEqual(cm.exception.code, 403)
        c, j, _ = self.req("POST", "/api/pricing/t-api/costs/import", {"csv": "vin,cost,floor\n" + "A" * 17 + ",20000,21000\nNOPE,1,1\n" + "A" * 17 + ",x,1\n"}, ck)
        self.assertEqual((c, j["imported"], j["rejected_count"]), (200, 1, 2))
    def test_no_secrets_or_pii_in_analysis(self):
        c, j, _ = self.req("GET", "/api/pricing/t-api/analysis"); s = json.dumps(j); self.assertNotIn("password", s.lower()); self.assertNotIn("csrf", s.lower())

if __name__ == "__main__":
    unittest.main(verbosity=2)
