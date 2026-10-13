"""Run: cd /workspace/dealer-bot-data && python3 -m unittest dealerbot.integrations.vinsolutions.tests.test_vin -v
All tests use a temp data dir and a local mock server. Nothing touches a real VinSolutions account or sends any message."""
import os, sys, json, tempfile, unittest, datetime, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))))
TMP = tempfile.mkdtemp(prefix="vin-test-")
os.environ["DEALERBOT_VIN_DATA"] = TMP
# Deploy layout keeps real tenants in <repo>/seed/tenants (copied to the data disk at boot). Make the private store visible to the
# read-only test without depending on a repo-local tenants/ folder: copy only its config into the temp data dir.
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))))
for _base in (os.path.join(_REPO, "dealer-bot-data", "tenants"), os.path.join(_REPO, "seed", "tenants")):
    _cfg = os.path.join(_base, "stevens-creek-chevrolet", "config.json")
    if os.path.isfile(_cfg):
        os.makedirs(os.path.join(TMP, "stevens-creek-chevrolet"), exist_ok=True)
        shutil.copy2(_cfg, os.path.join(TMP, "stevens-creek-chevrolet", "config.json"))
        break
from dealerbot.integrations.vinsolutions import adf, inbound, store, outcomes, metrics, digest, outbound, api, example
from dealerbot.integrations.vinsolutions.mock_server import MockVinSolutions

FX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures")
def rd(n):
    with open(os.path.join(FX, n), "rb") as f:
        return f.read()
TID = "t_" + "0" * 24


def mk_tenant(tid=TID):
    os.makedirs(os.path.join(TMP, tid), exist_ok=True)
    with open(os.path.join(TMP, tid, "config.json"), "w") as f:
        json.dump({"id": tid, "store_name": "Test Store"}, f)
    for f in ("leads.json", "activity.json", "outcomes.json", "outbox.json", "config.json"):
        p = os.path.join(TMP, tid, "vin", f)
        if os.path.exists(p): os.remove(p)
    return tid


class TestADF(unittest.TestCase):
    def test_spec_minimal(self):
        l = adf.parse_adf(rd("adf_spec_minimal.xml"))[0]
        self.assertEqual((l["first"], l["last"], l["phone10"], l["vehicle"]["model"]), ("John", "Doe", "3939993922", "Blazer"))
        self.assertEqual(l["request_date"], "2000-03-30T15:30:20-08:00")

    def test_full_thirdparty(self):
        l = adf.parse_adf(rd("adf_full_thirdparty.xml"))[0]
        self.assertEqual(l["email"], "jordan.sample@example.com"); self.assertEqual(l["phone10"], "4155550142")
        self.assertEqual(l["vehicle"]["stock"], "EX2107"); self.assertEqual(len(l["vehicles"]), 2)
        self.assertEqual(l["vehicles"][1]["interest"], "trade-in"); self.assertEqual(l["provider"], "ExampleLeadSite")
        self.assertIn("out-the-door", l["comments"]); self.assertEqual(l["timeframe"], "Within 30 days")

    def test_sloppy_quirks_and_multi_prospect(self):
        ls = adf.parse_adf(rd("adf_sloppy_quirks.xml"))
        self.assertEqual(len(ls), 2)
        a = ls[0]
        self.assertEqual((a["first"], a["last"], a["email"], a["phone10"]), ("Avery", "Q. Johnson", "avery.j@example.com", "4155550145"))
        self.assertTrue(a["resend"]); self.assertEqual(a["request_date"], "2026-09-29T09:15:00-05:00"); self.assertIn("& do you deliver", a["comments"])
        self.assertEqual(ls[1]["first"], "Maya")

    def test_hostile_entities_rejected(self):
        with self.assertRaises(adf.ADFError): adf.parse_adf(rd("adf_hostile_entities.xml"))

    def test_oversize_and_garbage(self):
        with self.assertRaises(adf.ADFError): adf.parse_adf("<adf>" + "x" * 300000)
        with self.assertRaises(adf.ADFError): adf.parse_adf("hello")
        with self.assertRaises(adf.ADFError): adf.parse_adf("<adf><prospect></prospect></adf>")

    def test_build_roundtrip(self):
        l = adf.parse_adf(rd("adf_full_thirdparty.xml"))[0]
        x = adf.build_adf({**l, "id": "C1"}, "Test Store", "Reply sent <b>&</b>")
        back = adf.parse_adf(x)[0]
        self.assertEqual(back["email"], l["email"]); self.assertIn("Reply sent", back["comments"]); self.assertTrue(back["resend"])


class TestInbound(unittest.TestCase):
    def test_adf_attachment(self):
        ls, m = inbound.parse_message(rd("email_adf_attachment.eml")); self.assertEqual(ls[0]["last"], "Sample"); self.assertEqual(m["format"], "adf")
    def test_adf_in_body(self):
        ls, _ = inbound.parse_message(rd("email_adf_body.eml")); self.assertEqual(len(ls), 2)
    def test_text_lead(self):
        l = inbound.parse_message(rd("email_leadsource_autotrader_style.eml"))[0][0]
        self.assertEqual((l["first"], l["last"], l["email"], l["vehicle"]["model"], l["vehicle"]["stock"], l["vehicle"]["price"]), ("Grace", "Liu", "grace.l@example.com", "Silverado 1500", "EX1240", "58995"))
        self.assertIn("accident", l["comments"])
    def test_html_table_lead(self):
        l = inbound.parse_message(rd("email_leadsource_html_table.eml"))[0][0]
        self.assertEqual((l["first"], l["last"], l["email"], l["phone10"], l["vehicle"]["stock"]), ("Maya", "Torres", "maya.t@example.com", "4155550117", "EX2107"))
        self.assertEqual(l["vehicle"]["model"], "Equinox")
    def test_newsletter_not_a_lead(self):
        with self.assertRaises(ValueError): inbound.parse_message(rd("email_not_a_lead.eml"))
    def test_bare_adf(self):
        ls, m = inbound.parse_message(rd("adf_full_thirdparty.xml")); self.assertEqual(m["format"], "adf-bare")
    def test_address_design(self):
        self.assertEqual(inbound.address_for("kabc", "x.example"), "leads+kabc@x.example")

    def test_ingest_dedupe_and_test_flag(self):
        t = mk_tenant()
        r = inbound.ingest(t, rd("email_adf_attachment.eml")); self.assertEqual(len(r["created"]), 1)
        r2 = inbound.ingest(t, rd("email_adf_attachment.eml")); self.assertEqual((len(r2["created"]), r2["duplicates"]), (0, 1))
        r3 = inbound.ingest(t, rd("adf_full_thirdparty.xml")); self.assertEqual(len(r3["created"]), 0)      # same lead via different path: fingerprint dedupe
        self.assertEqual(len(store.leads(t)), 1)
        rt = api.handle("POST", f"/api/vin/{t}/test-lead", {}, {}, b"")
        self.assertEqual(rt[0], 201); ls = store.leads(t); self.assertEqual(sum(1 for l in ls if l["test"]), 1)


class TestAPI(unittest.TestCase):
    def call(self, m, p, body=b"", q=None):
        c, h, raw = api.handle(m, p, q or {}, {}, body); return c, (json.loads(raw) if h["Content-Type"].startswith("application/json") else raw.decode())
    def test_inbound_endpoint(self):
        t = mk_tenant(); tok = store.ensure_token(t)
        c, j = self.call("POST", f"/api/vin/inbound/{tok}", rd("email_leadsource_html_table.eml")); self.assertEqual(c, 202); self.assertEqual(j["created"][0]["name"], "Maya Torres")
        c, j = self.call("POST", f"/api/vin/inbound/{tok}", rd("email_not_a_lead.eml")); self.assertEqual(c, 422)
        c, j = self.call("POST", "/api/vin/inbound/k" + "0" * 20, b"x"); self.assertEqual(c, 404)
        c, j = self.call("GET", f"/api/vin/inbound/{tok}"); self.assertEqual(c, 405)
    def test_status_states_and_disclaimer(self):
        t = mk_tenant(); c, j = self.call("GET", f"/api/vin/{t}/status")
        self.assertEqual(c, 200); self.assertEqual(j["state"], "requires_setup"); self.assertIn("not a VinSolutions", j["disclaimer"])
        self.assertTrue(j["inbound_domain_is_placeholder"]); self.assertEqual(j["outbound"]["state"], "requires_credentials")
        self.assertTrue(next(x for x in j["checklist"] if x["key"] == "api_partner")["blocked"])
    def test_config_validation(self):
        t = mk_tenant()
        c, j = self.call("POST", f"/api/vin/{t}/config", json.dumps({"outbound_mode": "api"}).encode()); self.assertEqual(c, 400)
        c, j = self.call("POST", f"/api/vin/{t}/config", json.dumps({"outbound_mode": "bcc_dry_run"}).encode()); self.assertEqual(c, 400)
        c, j = self.call("POST", f"/api/vin/{t}/config", json.dumps({"crm_adf_address": "nope"}).encode()); self.assertEqual(c, 400)
        c, j = self.call("POST", f"/api/vin/{t}/config", json.dumps({"crm_adf_address": "adf@crm.example", "outbound_mode": "bcc_dry_run"}).encode()); self.assertEqual(c, 200)
    def test_public_tenant_is_read_only_and_example_readonly(self):
        c, j = self.call("POST", "/api/vin/stevens-creek-chevrolet/test-lead"); self.assertEqual(c, 403)
        c, j = self.call("POST", "/api/vin/example-motors/test-lead"); self.assertEqual(c, 405)
        c, j = self.call("GET", "/api/vin/example-motors/money"); self.assertTrue(j["simulated"])
    def test_activity_requires_confirm_sent(self):
        t = mk_tenant()
        c, j = self.call("POST", f"/api/vin/{t}/activity", json.dumps({"kind": "reply_sent", "lead_id": "x", "delivery": "sent"}).encode()); self.assertEqual(c, 422)
        c, j = self.call("POST", f"/api/vin/{t}/activity", json.dumps({"kind": "reply_sent", "lead_id": "x", "delivery": "approved"}).encode()); self.assertEqual(c, 201)
    def test_bad_ids(self):
        self.assertEqual(self.call("GET", "/api/vin/..%2f/status")[0], 404); self.assertEqual(self.call("GET", "/api/vin/nope/status")[0], 404)


SOLD_CSV = """Customer Name,E-mail,Cell Phone,Stock #,Deal Status,Sold Date,Total Gross,Sales Rep
"Sample, Jordan",jordan.sample@example.com,(415) 555-0142,EX2107,Delivered,09/20/2026,"$2,450.00",Pat
Grace Liu,,415-555-0115,EX1240,Sold,09/25/2026,,Pat
Maya Torres,maya.t@example.com,,EX2107,Dead,09/24/2026,,Pat
Nobody Known,nobody@example.com,,EX0000,Delivered,09/26/2026,"($300.00)",Pat
Blank Status,blank@example.com,,,,09/26/2026,,
,,,,Delivered,09/26/2026,100,
Bad Date,bd@example.com,,,Delivered,not a date,100,
"""


class TestOutcomes(unittest.TestCase):
    def setUp(self):
        self.t = mk_tenant()
        inbound.ingest(self.t, rd("email_adf_attachment.eml")); inbound.ingest(self.t, rd("email_leadsource_autotrader_style.eml")); inbound.ingest(self.t, rd("email_leadsource_html_table.eml"))
        self.L = {l["first"]: l for l in store.leads(self.t)}
        for l in store.leads(self.t):                                   # make lead dates deterministic
            store.update_lead(self.t, l["id"], received_at="2026-09-18T10:00:00-05:00")

    def test_csv_parse_and_reject(self):
        p = outcomes.parse_csv(SOLD_CSV)
        self.assertEqual(p["mapping"]["status"], "Deal Status"); self.assertEqual(p["stats"]["sold"], 3); self.assertEqual(p["stats"]["lost"], 1)
        reasons = {r["reason"] for r in p["rejected"]}
        self.assertTrue(any("blank status" in r for r in reasons)); self.assertTrue(any("identify" in r for r in reasons)); self.assertTrue(any("usable date" in r for r in reasons))
        g = {r["last"]: r["gross"] for r in p["rows"] if r["status"] == "sold"}
        self.assertEqual(g["Sample"] if "Sample" in g else g.get("Jordan"), 2450.0)
        self.assertIsNone([r for r in p["rows"] if r["last"] == "Liu"][0]["gross"])          # blank gross is None, never 0
        self.assertEqual([r for r in p["rows"] if r["last"] == "Known"][0]["gross"], -300.0)
    def test_csv_needs_status_column(self):
        with self.assertRaises(ValueError): outcomes.parse_csv("Name,Email\nA B,a@example.com\n")
    def test_import_idempotent(self):
        a = outcomes.import_csv(self.t, SOLD_CSV, "sold.csv"); b = outcomes.import_csv(self.t, SOLD_CSV, "sold.csv")
        self.assertEqual((a["new"], b["new"], b["duplicates"]), (4, 0, 4))

    def _acts(self):
        store.add_activity(self.t, {"kind": "reply_sent", "lead_id": self.L["Jordan"]["id"], "at": "2026-09-18T10:05:00-05:00", "delivery": "sent"})
        store.add_activity(self.t, {"kind": "price_match_alert_sent", "action_id": "PM", "lead_id": self.L["Jordan"]["id"], "at": "2026-09-19T10:00:00-05:00", "delivery": "sent"})
        store.add_activity(self.t, {"kind": "reply_sent", "lead_id": self.L["Grace"]["id"], "at": "2026-09-18T10:07:00-05:00", "delivery": "approved"})     # approved only

    def test_attribution_conservative(self):
        self._acts(); outcomes.import_csv(self.t, SOLD_CSV); real = store.leads(self.t); acts = store.activity(self.t)
        rows = {r["last"]: r for r in store.outcomes(self.t)["rows"]}
        lead, how = outcomes.match_lead(rows["Sample"] if "Sample" in rows else rows["Jordan"], real)
        self.assertEqual(how, "email")
        self.assertEqual(outcomes.attribute(rows["Sample"], lead, acts, 14)[0], "influenced_price_match")
        gl, gh = outcomes.match_lead(rows["Liu"], real); self.assertEqual(gh, "phone")
        self.assertEqual(outcomes.attribute(rows["Liu"], gl, acts, 14)[0], "not_attributed")       # approved but never sent -> no credit
        self.assertEqual(outcomes.match_lead(rows["Known"], real)[0], None)
        self.assertEqual(outcomes.attribute(rows["Known"], None, acts)[0], "unmatched")
    def test_window_edges(self):
        self._acts(); outcomes.import_csv(self.t, SOLD_CSV); real = store.leads(self.t)
        acts = store.activity(self.t); lead = real[[l["first"] for l in real].index("Jordan")]
        row = {"date": "2026-09-20T00:00:00-05:00"}                       # alert sent 9/19 10:00 = 14h before -> inside a 1-day window
        self.assertEqual(outcomes.attribute(row, lead, acts, 1)[0], "influenced_price_match")
        row = {"date": "2026-09-25T00:00:00-05:00"}                       # 5+ days after the last touch -> outside a 3-day window
        self.assertEqual(outcomes.attribute(row, lead, acts, 3)[0], "not_attributed")
        row = {"date": "2026-09-18T09:00:00-05:00"}                       # sale BEFORE the lead arrived
        self.assertEqual(outcomes.attribute(row, lead, acts, 14)[0], "not_attributed")
        row = {"date": "2027-03-01T00:00:00-05:00"}                       # lead older than 90 days
        self.assertEqual(outcomes.attribute(row, lead, acts, 400)[0], "not_attributed")
    def test_test_leads_never_count(self):
        api.handle("POST", f"/api/vin/{self.t}/test-lead", {}, {}, b"")
        m = metrics.compute(self.t, days=365, market=(None, None)); self.assertEqual(m["leads"]["test_excluded"], 1)
        self.assertEqual(m["leads"]["received"], 3)

    def test_metrics_end_to_end(self):
        self._acts(); outcomes.import_csv(self.t, SOLD_CSV)
        now = datetime.datetime.fromisoformat("2026-09-29T12:00:00-05:00")
        m = metrics.compute(self.t, days=30, now=now, market=(None, None))
        self.assertEqual((m["leads"]["received"], m["leads"]["answered"], m["leads"]["missed"]), (3, 1, 2))
        self.assertEqual(m["response"]["median_sec"], 300); self.assertEqual(m["leads"]["approved_not_sent"], 1)
        self.assertEqual(m["deals"]["sold"], 3); self.assertEqual(m["deals"]["gross_total"], 2150.0); self.assertEqual(m["deals"]["rows_without_gross"], 1)
        a = m["deals"]["attribution"]; self.assertEqual((a["influenced_price_match"], a["unmatched"], a["not_attributed"]), (1, 1, 1))
        self.assertNotIn("caused", json.dumps(m["rules"]).replace("Influenced is not caused", "").replace("would not have", ""))

    def test_empty_state_has_no_numbers(self):
        t = mk_tenant("t_" + "1" * 24); m = metrics.compute(t, days=30, market=(None, None))
        self.assertTrue(m["empty"]["leads"] and m["empty"]["outcomes"]); self.assertIsNone(m["deals"]["gross_total"]); self.assertIsNone(m["response"]["median_sec"])
        self.assertIsNone(m["leads"]["answered_rate"]); self.assertEqual(m["deals"]["sold"], 0)
        d = digest.build(t, "Test Store", m=m); self.assertIn("nothing to report", d["text"]); self.assertIs(d["sent"], False)

    def test_first_response_import(self):
        csvt = "Name,Email,Deal Status,Status Date,First Response Date\nJordan Sample,jordan.sample@example.com,Appointment Set,09/19/2026,09/18/2026 10:20 AM\n"
        r = outcomes.import_csv(self.t, csvt); self.assertEqual(r["first_responses_linked"], 1)
        m = metrics.compute(self.t, days=30, now=datetime.datetime.fromisoformat("2026-09-29T12:00:00-05:00"), market=(None, None))
        self.assertEqual(m["response"]["median_sec"], 1200)


class TestOutbound(unittest.TestCase):
    def setUp(self):
        self.t = mk_tenant("t_" + "2" * 24); inbound.ingest(self.t, rd("email_adf_attachment.eml")); self.lead = store.leads(self.t)[0]
        store.add_activity(self.t, {"kind": "reply_sent", "lead_id": self.lead["id"], "delivery": "sent", "summary": "Sent reply about the Equinox, incl. \"quotes\", commas"})
        store.add_activity(self.t, {"kind": "reply_sent", "lead_id": self.lead["id"], "delivery": "approved", "summary": "not sent yet"})

    def test_default_off_and_no_smtp(self):
        self.assertEqual(store.load_cfg(self.t)["outbound_mode"], "off")
        with self.assertRaises(outbound.NotEnabled): outbound.enqueue_dry_run(self.t)
        with self.assertRaises(outbound.NotEnabled): outbound.smtp_send("x")
    def test_csv_export(self):
        txt, n = outbound.export_csv(self.t)
        import csv, io; rows = list(csv.DictReader(io.StringIO(txt))); self.assertEqual(n, 2)
        self.assertEqual(rows[0]["customer_email"], "jordan.sample@example.com"); self.assertIn("quotes", rows[0]["summary"]); self.assertEqual(rows[1]["delivery_state"], "approved")
        api.handle("POST", f"/api/vin/{self.t}/test-lead", {}, {}, b""); self.assertEqual(outbound.export_csv(self.t)[1], 2)         # test leads excluded
    def test_dry_run_builds_but_never_sends(self):
        cfg = store.load_cfg(self.t); cfg.update(outbound_mode="bcc_dry_run", crm_adf_address="adf@crm.example"); store.save_cfg(self.t, cfg)
        self.assertEqual(outbound.enqueue_dry_run(self.t, "Test Store"), 1); self.assertEqual(outbound.enqueue_dry_run(self.t, "Test Store"), 0)
        b = store.outbox(self.t)[0]; self.assertFalse(b["sent"]); self.assertTrue(b["dry_run"]); self.assertEqual(b["to"], "adf@crm.example"); self.assertTrue(adf.parse_adf(b["adf_xml"]))
    def test_api_adapter_blocked_without_credentials(self):
        a = outbound.VinSolutionsAPIAdapter(env={})
        self.assertEqual(a.status(self.t)["state"], "requires_credentials")
        with self.assertRaises(outbound.MissingCredentials): a.fetch_outcomes(self.t, "2026-01-01")
        cfg = store.load_cfg(self.t); cfg["outbound_mode"] = "api"; store.save_cfg(self.t, cfg)
        with self.assertRaises(outbound.MissingCredentials): a.log_note(self.t, {**self.lead, "crm_lead_id": "V-1"}, {"kind": "note"})
    def test_api_adapter_against_mock_server(self):
        mock = MockVinSolutions()
        try:
            a = outbound.VinSolutionsAPIAdapter(base_url=mock.base, token_url=mock.base + "/oauth/token", env=mock.env())
            cfg = store.load_cfg(self.t); cfg["outbound_mode"] = "api"; store.save_cfg(self.t, cfg)
            with self.assertRaises(outbound.NotEnabled): a.log_note(self.t, self.lead, {"kind": "reply_sent"})        # no crm_lead_id -> refuse, use CSV
            a.log_note(self.t, {**self.lead, "crm_lead_id": "V-1001"}, {"kind": "reply_sent", "summary": "hi"})
            self.assertEqual(mock.notes[0]["lead"], "V-1001"); self.assertIn("Dealer Bot", mock.notes[0]["note"])
            self.assertEqual(a.fetch_outcomes(self.t, "2026-09-01")["leads"][0]["status"], "Sold")
            bad = outbound.VinSolutionsAPIAdapter(base_url=mock.base, token_url=mock.base + "/oauth/token", env={**mock.env(), "VIN_API_KEY": "wrong"})
            with self.assertRaises(Exception): bad.fetch_outcomes(self.t, "2026-09-01")
        finally:
            mock.close()

    def test_no_secrets_written_to_disk(self):
        for root, _, fs in os.walk(TMP):
            for f in fs:
                with open(os.path.join(root, f), errors="ignore") as fh:
                    self.assertNotIn("mock-secret", fh.read())


class TestExample(unittest.TestCase):
    def test_example_is_labelled_simulated(self):
        d = example.build(); m = metrics.compute("example-motors", data=d, simulated=True, market=(None, None))
        self.assertTrue(m["simulated"]); self.assertTrue(all(l.get("simulated") for l in d["leads"])); self.assertTrue(all("example.com" in l["email"] for l in d["leads"]))
        self.assertIn("SIMULATED", digest.build("example-motors", "Example", m=m)["text"])
        self.assertTrue(m["deals"]["gross_total"] is None or m["deals"]["gross_total"] > 0)

    def test_digest_never_sends(self):
        import inspect
        src = inspect.getsource(digest)
        for bad in ("smtplib", "sendmail", "urlopen", "requests", "socket"): self.assertNotIn(bad, src)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
