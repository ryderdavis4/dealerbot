import unittest, json, os, sys, time, datetime, zoneinfo, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
from harness import Client, config, db, service, security, timeutil, providers

HTTPD, BASE = H.start_server()
PT = zoneinfo.ZoneInfo("America/Los_Angeles")

def pt(y, m, d, hh, mm=0):
    return datetime.datetime(y, m, d, hh, mm, tzinfo=PT).timestamp()

def setup_tenant(email, store="Test Motors", **kw):
    c = Client(BASE)
    st, j, _ = c.signup(email, store, **kw)
    assert st == 201, (st, j)
    tid = j["tenant_id"]
    H.write_inventory(tid, [H.unit(), H.unit("1TESTVIN0000000002", "T101", "Equinox", "RS", 31990.0), H.unit("1TESTVIN0000000003", "T102", "Trax", "LS", 21195.0)])
    c.post("/api/v2/settings", {"address": "1 Main St, Testville, CA 95000", "phone": "(408) 555-0100", "rep_name": "Alex Internet"})
    return c, tid, j["intake_secret"]

def key_of(tid): return service.tenant_row(tid)["key"]

def post_adf(client, tid, secret, xml, headers=None):
    h = {"X-Lead-Secret": secret}; h.update(headers or {})
    return client.req("POST", f"/api/v2/intake/{key_of(tid)}/adf", raw=xml, ctype="application/xml", headers=h, csrf=False, origin=False)

class Base(unittest.TestCase):
    def setUp(self):
        config.set_fixed_now(pt(2026, 9, 29, 11))       # Tue 11:00 AM PT: inside the send window
        security.LIMITER.reset_all()
    def tearDown(self):
        config.set_fixed_now(None)

# =========================================================================================================
class TestAuth(Base):
    def test_signup_login_logout_and_cookie_flags(self):
        c = Client(BASE)
        st, j, h = c.signup("owner@auth.example", "Auth Motors")
        self.assertEqual(st, 201)
        sc = h["Set-Cookie"]
        self.assertIn("HttpOnly", sc); self.assertIn("SameSite=Lax", sc); self.assertIn("Path=/", sc)
        self.assertNotIn("Secure", sc)                                    # plain http in tests
        st, me, _ = c.get("/api/v2/auth/me")
        self.assertTrue(me["signed_in"]); self.assertEqual(me["user"]["role"], "manager"); self.assertEqual(me["tenant"]["name"], "Auth Motors")
        st, _, _ = c.post("/api/v2/auth/logout")
        self.assertEqual(st, 200)
        self.assertFalse(c.get("/api/v2/auth/me")[1]["signed_in"])
        st, j, _ = c.login("owner@auth.example")
        self.assertEqual(st, 200)

    def test_secure_cookie_over_https(self):
        c = Client(BASE)
        st, j, h = c.post("/api/v2/auth/signup", {"email": "https@auth.example", "name": "H", "password": "correct horse battery", "store_name": "Https Motors",
                          "website_url": "https://x.example", "brands": []}, headers={"X-Forwarded-Proto": "https"})
        self.assertEqual(st, 201); self.assertIn("Secure", h["Set-Cookie"])

    def test_passwords_are_hashed_with_salt(self):
        Client(BASE).signup("hash1@auth.example", "Hash One"); Client(BASE).signup("hash2@auth.example", "Hash Two")
        rows = {r["email"]: r["pw_hash"] for r in db.all_("SELECT email, pw_hash FROM users WHERE email LIKE 'hash%@auth.example'")}
        for pw in rows.values():
            self.assertTrue(pw.startswith("scrypt$")); self.assertNotIn("correct horse", pw)
        self.assertNotEqual(*rows.values())        # per-user salt
        dump = open(config.DB_PATH, "rb").read() + (open(config.DB_PATH + "-wal", "rb").read() if os.path.exists(config.DB_PATH + "-wal") else b"")
        self.assertNotIn(b"correct horse battery", dump)

    def test_weak_password_and_duplicate_email_and_bad_input(self):
        c = Client(BASE); security.LIMITER.reset_all()
        self.assertEqual(c.signup("weak@auth.example", password="short")[0], 400)
        self.assertEqual(c.signup("weak@auth.example", password="aaaaaaaaaaaa")[0], 400)
        security.LIMITER.reset_all()
        self.assertEqual(c.signup("not-an-email")[0], 400)
        self.assertEqual(c.signup("x@auth.example", store="<script>alert(1)</script>")[0], 400)
        self.assertEqual(c.signup("x@auth.example", timezone="Mars/Base")[0], 400)
        self.assertEqual(c.signup("x@auth.example", role="manager")[0], 400)   # unknown field rejected
        security.LIMITER.reset_all()
        self.assertEqual(Client(BASE).signup("dupe@auth.example")[0], 201)
        st, j, _ = Client(BASE).signup("DUPE@auth.example")
        self.assertEqual(st, 409)

    def test_wrong_password_generic_and_lockout(self):
        Client(BASE).signup("lock@auth.example")
        c = Client(BASE)
        st, j, _ = c.login("lock@auth.example", "wrong-password-1")
        st2, j2, _ = c.login("nobody@auth.example", "wrong-password-1")
        self.assertEqual((st, st2), (401, 401)); self.assertEqual(j["error"], j2["error"])       # no account enumeration
        for _ in range(8): c.login("lock@auth.example", "wrong-password-x")
        st, j, _ = c.login("lock@auth.example")                                                      # even the right password is throttled now
        self.assertEqual(st, 429)

    def test_csrf_required_on_state_changes(self):
        c, tid, _ = setup_tenant("csrf@auth.example")
        st, j, _ = c.req("POST", "/api/v2/leads/test", {}, csrf=False)
        self.assertEqual(st, 403); self.assertIn("CSRF", j["error"])
        st, j, _ = c.req("POST", "/api/v2/leads/test", {}, headers={"X-CSRF-Token": "wrong"}, csrf=False)
        self.assertEqual(st, 403)
        st, j, _ = c.req("POST", "/api/v2/leads/test", {}, headers={"Origin": "https://evil.example"})     # right token, wrong origin
        self.assertEqual(st, 403)
        st, j, _ = c.req("POST", "/api/v2/leads/test", {}, headers={"Origin": ""}, origin=False)
        self.assertIn(st, (403,))                                                                          # no origin/referer: blocked
        self.assertEqual(c.post("/api/v2/leads/test", {})[0], 201)
        st, j, _ = c.req("POST", "/api/v2/leads/test", raw="a=b", ctype="application/x-www-form-urlencoded")  # form posts can't be JSON API calls
        self.assertEqual(st, 415)

    def test_login_csrf_origin_check(self):
        Client(BASE).signup("lcsrf@auth.example")
        st, j, _ = Client(BASE).req("POST", "/api/v2/auth/login", {"email": "lcsrf@auth.example", "password": "correct horse battery"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(st, 403)

    def test_unauthenticated_blocked_and_session_revocation(self):
        for path in ("/api/v2/leads", "/api/v2/drafts", "/api/v2/inventory", "/api/v2/metrics", "/api/v2/checklist", "/api/v2/audit", "/api/v2/team", "/api/v2/outbox"):
            self.assertEqual(Client(BASE).get(path)[0], 401, path)
        c, tid, _ = setup_tenant("sess@auth.example")
        tok = c.cookie().value
        c2 = Client(BASE); c2.jar.set_cookie(c.cookie())
        self.assertEqual(c2.get("/api/v2/leads")[0], 200)
        c.post("/api/v2/auth/logout")
        self.assertEqual(c2.get("/api/v2/leads")[0], 401)            # server-side session destroyed, stolen cookie is dead
        self.assertEqual(db.one("SELECT COUNT(*) n FROM sessions WHERE id_hash=?", (tok,))["n"], 0)   # only a hash is stored

    def test_session_expiry(self):
        c, tid, _ = setup_tenant("exp@auth.example")
        self.assertEqual(c.get("/api/v2/leads")[0], 200)
        config.set_fixed_now(config.now() + config.SESSION_TTL + 10)
        self.assertEqual(c.get("/api/v2/leads")[0], 401)

    def test_roles_invite_flow(self):
        mgr, tid, _ = setup_tenant("boss@roles.example", "Roles Motors")
        self.assertEqual(Client(BASE).post("/api/v2/team/invite", {"email": "s@roles.example", "role": "salesperson"})[0], 401)
        st, j, _ = mgr.post("/api/v2/team/invite", {"email": "sales@roles.example", "role": "salesperson"})
        self.assertEqual(st, 201); token = j["invite_link"].split("/join/")[1]
        sp = Client(BASE)
        st, j, _ = sp.post("/api/v2/auth/accept-invite", {"token": token, "name": "Sam Sales", "password": "another good password"})
        self.assertEqual(st, 200); sp.csrf = j["csrf"]
        self.assertEqual(sp.post("/api/v2/auth/accept-invite", {"token": token, "name": "x", "password": "another good password"})[0], 400)   # single use
        me = sp.get("/api/v2/auth/me")[1]
        self.assertEqual(me["user"]["role"], "salesperson"); self.assertEqual(me["tenant"]["id"], tid)
        # salesperson can work leads but not manager-only things
        self.assertEqual(sp.get("/api/v2/leads")[0], 200)
        self.assertEqual(sp.get("/api/v2/audit")[0], 403)
        self.assertEqual(sp.post("/api/v2/settings", {"name": "Hacked"})[0], 403)
        self.assertEqual(sp.post("/api/v2/team/invite", {"email": "z@roles.example", "role": "manager"})[0], 403)
        self.assertEqual(sp.post("/api/v2/sync", {})[0], 403)
        self.assertEqual(sp.post("/api/v2/intake/rotate", {})[0], 403)
        self.assertEqual(sp.get("/api/v2/intake")[0], 403)
        # remove member kills sessions
        uid = me["user"]["id"]
        self.assertEqual(mgr.post(f"/api/v2/team/{uid}/remove", {})[0], 200)
        self.assertEqual(sp.get("/api/v2/leads")[0], 401)

# =========================================================================================================
class TestTenantIsolation(Base):
    def test_no_cross_tenant_access(self):
        a, ta, sa = setup_tenant("a@iso.example", "Alpha Motors")
        b, tb, sb = setup_tenant("b@iso.example", "Bravo Motors")
        st, j, _ = post_adf(a, ta, sa, H.adf(email="alpha-shopper@example.com"))
        self.assertEqual(st, 201); la = j["lead_id"]
        st, j, _ = post_adf(b, tb, sb, H.adf(email="bravo-shopper@example.com"))
        lb = j["lead_id"]
        # lists only show own
        self.assertEqual([l["id"] for l in a.get("/api/v2/leads")[1]["leads"]], [la])
        self.assertEqual([l["id"] for l in b.get("/api/v2/leads")[1]["leads"]], [lb])
        # direct-object access across tenants: 404, for every verb
        self.assertEqual(b.get(f"/api/v2/leads/{la}")[0], 404)
        self.assertEqual(b.post(f"/api/v2/leads/{la}/action", {"action": "staff"})[0], 404)
        self.assertEqual(b.post(f"/api/v2/leads/{la}/reply", {"text": "hi"})[0], 404)
        da = a.get("/api/v2/drafts")[1]["drafts"]; self.assertTrue(da)
        for d in da:
            for act in ("approve", "reject", "edit", "regenerate"):
                self.assertEqual(b.post(f"/api/v2/drafts/{d['id']}/{act}", {"body": "x"})[0], 404, act)
        self.assertNotIn("alpha-shopper", json.dumps(b.get("/api/v2/drafts")[1]))
        self.assertNotIn("Alpha", json.dumps(b.get("/api/v2/audit")[1]))
        self.assertNotIn("alpha-shopper", json.dumps(b.get("/api/v2/outbox")[1]))
        # appointment cross-access
        aid = a.post("/api/v2/appointments", {"lead_id": la, "start": config.now() + 86400})[1]["id"]
        self.assertEqual(b.post(f"/api/v2/appointments/{aid}", {"status": "cancelled"})[0], 404)
        self.assertEqual(b.post("/api/v2/appointments", {"lead_id": la, "start": config.now() + 86400})[0], 404)
        self.assertEqual(b.get("/api/v2/appointments")[1]["appointments"], [])
        # metrics and inventory are per tenant
        self.assertEqual(b.get("/api/v2/metrics")[1]["leads"], 1)
        # a tenant id in the query string / body can't switch tenants
        self.assertEqual(len(b.get(f"/api/v2/leads?tenant={ta}&tenant_id={ta}")[1]["leads"]), 1)
        # legacy public API doesn't expose platform tenants
        self.assertEqual(Client(BASE).get(f"/api/tenants/{ta}")[0], 404)
        self.assertEqual(Client(BASE).get(f"/api/tenants/{ta}/inventory")[0], 404)
        self.assertNotIn(ta, json.dumps(Client(BASE).get("/api/tenants")[1]))

    def test_lead_secret_is_per_tenant(self):
        a, ta, sa = setup_tenant("a2@iso.example", "Alpha Two")
        b, tb, sb = setup_tenant("b2@iso.example", "Bravo Two")
        st, j, _ = post_adf(a, ta, sb, H.adf(email="x1@example.com"))        # B's secret on A's endpoint
        self.assertEqual(st, 401)
        self.assertEqual(a.get("/api/v2/leads")[1]["total"], 0)
        st, j, _ = post_adf(b, tb, sa, H.adf(email="x2@example.com"))
        self.assertEqual(st, 401)

# =========================================================================================================
class TestLeadIntake(Base):
    def setUp(self):
        super().setUp()
        self.c, self.tid, self.secret = setup_tenant(f"intake{time.time_ns()}@li.example", "Intake Motors")

    def test_adf_creates_lead_with_real_inventory_draft(self):
        st, j, _ = post_adf(self.c, self.tid, self.secret, H.adf())
        self.assertEqual(st, 201, j)
        d = self.c.get(f"/api/v2/leads/{j['lead_id']}")[1]
        L = d["lead"]
        self.assertEqual((L["first"], L["last"], L["email"], L["source"]), ("Casey", "Shopper", "casey@example.com", "CarGurus")); self.assertTrue(L["phone"].startswith("+1415"))
        self.assertEqual(L["unit"]["stock_number"], "T100"); self.assertFalse(L["sms_consent"]); self.assertFalse(L["is_test"])
        em = [x for x in d["drafts"] if x["channel"] == "email"][0]
        self.assertEqual(em["status"], "pending"); self.assertEqual(em["drafter"], "template")
        self.assertIn("$22,019", em["body"]); self.assertIn("stock T100", em["body"]); self.assertIn("1 Main St", em["body"]); self.assertIn("unsubscribe", em["body"].lower())
        self.assertEqual(em["facts"]["unit"]["vin"], "1TESTVIN0000000001")                        # real inventory data with capture time
        self.assertEqual(em["facts"]["unit"]["captured_at"], "2026-09-29T12:00:00-05:00")
        sms = [x for x in d["drafts"] if x["channel"] == "sms"][0]
        self.assertEqual(sms["status"], "held_consent")                                           # ADF carries no consent => text held
        self.assertEqual(self.c.get("/api/v2/outbox")[1]["outbox"], [])                           # nothing sent

    def test_draft_never_invents_price_when_unit_not_found(self):
        st, j, _ = post_adf(self.c, self.tid, self.secret, H.adf(email="nf@example.com", model="Corvette", stock="ZZZ999"))
        d = self.c.get(f"/api/v2/leads/{j['lead_id']}")[1]
        em = [x for x in d["drafts"] if x["channel"] == "email"][0]
        self.assertNotIn("$", em["body"]); self.assertIn("checking our current inventory", em["body"])
        self.assertIsNone(em["facts"]["unit"])

    def test_json_webhook(self):
        body = {"first_name": "Jo", "last_name": "Json", "email": "jo@example.com", "phone": "(415) 555-0177", "source": "Website",
                "vehicle": {"year": 2026, "make": "Chevrolet", "model": "Equinox", "trim": "RS"}, "comments": "Quisiera probar el auto, gracias", "id": "ext-1",
                "sms_consent": True, "sms_consent_text": "I agree to receive texts from Intake Motors"}
        st, j, _ = self.c.req("POST", f"/api/v2/intake/{key_of(self.tid)}/json", raw=json.dumps(body), headers={"X-Lead-Secret": self.secret}, csrf=False, origin=False)
        self.assertEqual(st, 201, j)
        L = self.c.get(f"/api/v2/leads/{j['lead_id']}")[1]
        self.assertEqual(L["lead"]["lang"], "es"); self.assertTrue(L["lead"]["sms_consent"]); self.assertEqual(L["lead"]["unit"]["model"], "Equinox")
        self.assertEqual([x["status"] for x in L["drafts"] if x["channel"] == "sms"], ["pending"])   # documented consent => draft not held
        # consent flag without wording is NOT consent
        b2 = dict(body, id="ext-2", email="jo2@example.com", phone="(415) 555-0188", sms_consent_text="")
        st, j2, _ = self.c.req("POST", f"/api/v2/intake/{key_of(self.tid)}/json", raw=json.dumps(b2), headers={"X-Lead-Secret": self.secret}, csrf=False, origin=False)
        L2 = self.c.get(f"/api/v2/leads/{j2['lead_id']}")[1]
        self.assertFalse(L2["lead"]["sms_consent"])

    def test_secret_required_and_rotation(self):
        k = key_of(self.tid); url = f"/api/v2/intake/{k}/json"
        body = json.dumps({"first_name": "A", "email": "a@example.com"})
        for hdr in ({}, {"X-Lead-Secret": "nope"}, {"X-Lead-Secret": ""}):
            self.assertEqual(self.c.req("POST", url, raw=body, headers=hdr, csrf=False, origin=False)[0], 401)
        self.assertEqual(self.c.req("POST", url + "?secret=" + self.secret, raw=body, csrf=False, origin=False)[0], 201)   # query-string form also works
        st, j, _ = self.c.post("/api/v2/intake/rotate", {})
        new = j["secret"]
        self.assertEqual(self.c.req("POST", url, raw=json.dumps({"first_name": "B", "email": "b@example.com"}), headers={"X-Lead-Secret": self.secret}, csrf=False, origin=False)[0], 401)
        self.assertEqual(self.c.req("POST", url, raw=json.dumps({"first_name": "B", "email": "b@example.com"}), headers={"X-Lead-Secret": new}, csrf=False, origin=False)[0], 201)
        self.assertEqual(self.c.req("POST", "/api/v2/intake/kdeadbeefdeadbeef/json", raw=body, headers={"X-Lead-Secret": new}, csrf=False, origin=False)[0], 401)
        row = db.one("SELECT lead_secret FROM tenants WHERE id=?", (self.tid,))["lead_secret"]
        self.assertNotEqual(row, new); self.assertEqual(len(row), 64)                                                    # only a hash stored

    def test_hostile_and_malformed_input(self):
        k = key_of(self.tid)
        xxe = '<?xml version="1.0"?><!DOCTYPE adf [<!ENTITY a SYSTEM "file:///etc/passwd">]><adf><prospect><customer><contact><name part="full">&a;</name><email>a@example.com</email></contact></customer></prospect></adf>'
        self.assertEqual(post_adf(self.c, self.tid, self.secret, xxe)[0], 400)
        bomb = '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]><adf/>'
        self.assertEqual(post_adf(self.c, self.tid, self.secret, bomb)[0], 400)
        self.assertEqual(post_adf(self.c, self.tid, self.secret, "not xml at all")[0], 400)
        self.assertEqual(post_adf(self.c, self.tid, self.secret, "<adf><prospect></prospect></adf>")[0], 400)
        self.assertEqual(post_adf(self.c, self.tid, self.secret, H.adf(email="bad", phone="12"))[0], 400)               # no way to reach the shopper
        self.assertEqual(self.c.req("POST", f"/api/v2/intake/{k}/json", raw="[1,2]", headers={"X-Lead-Secret": self.secret}, csrf=False, origin=False)[0], 400)
        self.assertEqual(self.c.req("POST", f"/api/v2/intake/{k}/json", raw="{bad", headers={"X-Lead-Secret": self.secret}, csrf=False, origin=False)[0], 400)
        big = self.c.req("POST", f"/api/v2/intake/{k}/json", raw="{" + '"comments":"' + "x" * 300000 + '"}', headers={"X-Lead-Secret": self.secret}, csrf=False, origin=False)
        self.assertEqual(big[0], 413)
        self.assertEqual(self.c.req("POST", f"/api/v2/intake/{k}/adf", raw="<adf/>", ctype="application/json", headers={"X-Lead-Secret": self.secret}, csrf=False, origin=False)[0], 415)
        # HTML/script in fields is stored inert (UI escapes) and control chars stripped
        self.assertEqual(post_adf(self.c, self.tid, self.secret, H.adf(first="Eve", comments="bell\x07 char", email="eve0@example.com"))[0], 400)   # invalid XML char
        st, j, _ = self.c.req("POST", f"/api/v2/intake/{k}/json", raw=json.dumps({"first_name": "Eve", "email": "eve@example.com", "comments": "<script>alert(1)</script>\u0007 hi"}),
                              headers={"X-Lead-Secret": self.secret}, csrf=False, origin=False)
        self.assertEqual(st, 201)
        cm = self.c.get(f"/api/v2/leads/{j['lead_id']}")[1]["lead"]["comments"]
        self.assertNotIn("\x07", cm); self.assertIn("<script>", cm)      # stored as inert text; the UI escapes on render

    def test_duplicate_leads_are_deduped(self):
        st1, j1, _ = post_adf(self.c, self.tid, self.secret, H.adf(email="dupe@example.com"))
        st2, j2, _ = post_adf(self.c, self.tid, self.secret, H.adf(email="dupe@example.com"))
        self.assertEqual((st1, st2), (201, 200)); self.assertTrue(j2["duplicate"]); self.assertEqual(j1["lead_id"], j2["lead_id"])
        self.assertEqual(len([d for d in self.c.get("/api/v2/drafts?status=all")[1]["drafts"] if d["lead_id"] == j1["lead_id"]]), 2)  # not re-drafted

    def _email(self, raw):
        return self.c.req("POST", f"/api/v2/intake/{key_of(self.tid)}/email", raw=raw, ctype="message/rfc822", headers={"X-Lead-Secret": self.secret}, csrf=False, origin=False)

    def test_inbound_email_parser(self):
        # 1. ADF as an attachment-in-body email
        eml = ("From: leads@cargurus.com\r\nTo: leads@intake.example\r\nSubject: New CarGurus Lead\r\nMessage-ID: <m1@x>\r\nContent-Type: text/plain\r\n\r\n" + H.adf(email="mailadf@example.com"))
        st, j, _ = self._email(eml)
        self.assertEqual((st, j["result"]), (201, "lead"))
        self.assertEqual(self.c.get(f"/api/v2/leads/{j['lead_id']}")[1]["lead"]["channel_in"], "email")
        # 2. plain-text labelled lead
        eml = ("From: notifications@truecar.com\r\nSubject: TrueCar lead: Sam Label\r\nMessage-ID: <m2@x>\r\n\r\nName: Sam Label\r\nEmail: sam.label@example.com\r\nPhone: 415-555-0166\r\nVehicle: 2026 Chevrolet Equinox RS\r\nComments: Is it in stock?\r\n")
        st, j, _ = self._email(eml)
        self.assertEqual((st, j["result"]), (201, "lead"))
        L = self.c.get(f"/api/v2/leads/{j['lead_id']}")[1]["lead"]
        self.assertEqual((L["source"], L["email"], L["vehicle"]["model"]), ("TrueCar", "sam.label@example.com", "Equinox"))
        # 3. auto-responders / bounces / non-leads are ignored, not turned into leads
        for eml in ("From: mailer-daemon@x.example\r\nSubject: Undelivered\r\n\r\nfailed",
                    "From: bob@example.com\r\nSubject: Out of office\r\nAuto-Submitted: auto-replied\r\n\r\nI am away",
                    "From: newsletter@example.com\r\nSubject: Sale!\r\n\r\nbuy now"):
            st, j, _ = self._email(eml)
            self.assertEqual((st, j["result"]), (200, "ignored"))
        # 4. customer reply matches the lead by sender and stops follow-ups; STOP opts out
        st, j, _ = post_adf(self.c, self.tid, self.secret, H.adf(email="replier@example.com"))
        lid = j["lead_id"]
        st, j, _ = self._email("From: replier@example.com\r\nSubject: Re: Your Trax\r\nIn-Reply-To: <abc@x>\r\n\r\nSaturday at 10 works.\r\n\r\nOn Mon, Casey wrote:\r\n> hi")
        self.assertEqual((st, j["result"]), (200, "reply"))
        d = self.c.get(f"/api/v2/leads/{lid}")[1]
        self.assertEqual(d["lead"]["status"], "replied"); self.assertEqual(d["messages"][0]["body"], "Saturday at 10 works.")
        st, j, _ = post_adf(self.c, self.tid, self.secret, H.adf(email="stopper@example.com"))
        lid2 = j["lead_id"]
        st, j, _ = self._email("From: stopper@example.com\r\nSubject: Re: hello\r\nIn-Reply-To: <abc@x>\r\n\r\nSTOP\r\n")
        self.assertTrue(j["opted_out"])
        d = self.c.get(f"/api/v2/leads/{lid2}")[1]
        self.assertEqual(d["lead"]["stopped"], "opt_out"); self.assertTrue(all(x["status"] == "cancelled" for x in d["drafts"]))
        # 5. reply from an unknown sender is ignored
        st, j, _ = self._email("From: stranger@example.com\r\nSubject: Re: x\r\nIn-Reply-To: <a@x>\r\n\r\nhello")
        self.assertEqual(j["result"], "ignored")

    def test_realtime_rev_counter_and_test_lead_button(self):
        r0 = self.c.get("/api/v2/rev")[1]["rev"]
        st, j, _ = self.c.post("/api/v2/leads/test", {})
        self.assertEqual(st, 201); self.assertIn("TEST", j["note"])
        self.assertGreater(self.c.get("/api/v2/rev")[1]["rev"], r0)             # clients poll this to refresh the inbox
        L = self.c.get(f"/api/v2/leads/{j['lead_id']}")[1]
        self.assertTrue(L["lead"]["is_test"]); self.assertEqual(L["lead"]["source"], "TEST")
        self.assertTrue(L["lead"]["email"].endswith("@example.com"))
        m = self.c.get("/api/v2/metrics")[1]
        self.assertTrue(m["empty"]); self.assertEqual(m["leads"], 0); self.assertGreaterEqual(m["test_leads_excluded"], 1)   # tests never pollute metrics

    def test_intake_rate_limit(self):
        k = key_of(self.tid)
        codes = [self.c.req("POST", f"/api/v2/intake/{k}/json", raw="{}", headers={"X-Lead-Secret": "bad"}, csrf=False, origin=False)[0] for _ in range(25)]
        self.assertIn(429, codes)

# =========================================================================================================
class TestApprovalPipeline(Base):
    def setUp(self):
        super().setUp()
        self.c, self.tid, self.secret = setup_tenant(f"appr{time.time_ns()}@ap.example", "Approval Motors")
        st, j, _ = post_adf(self.c, self.tid, self.secret, H.adf(email=f"s{time.time_ns()}@example.com"))
        self.lid = j["lead_id"]
        self.drafts = self.c.get(f"/api/v2/leads/{self.lid}")[1]["drafts"]
        self.email = [d for d in self.drafts if d["channel"] == "email"][0]; self.sms = [d for d in self.drafts if d["channel"] == "sms"][0]
    def status(self, did): return [d for d in self.c.get(f"/api/v2/leads/{self.lid}")[1]["drafts"] if d["id"] == did][0]

    def test_nothing_sends_without_approval(self):
        self.assertEqual(self.email["status"], "pending")
        for _ in range(3): service.run_due()
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"], 0)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM messages WHERE tenant_id=? AND direction='out'", (self.tid,))["n"], 0)
        # even a draft forced into 'approved' with no approver is refused by the delivery layer
        db.run("UPDATE drafts SET status='approved' WHERE id=?", (self.email["id"],))
        self.assertEqual(service.deliver(self.email["id"])["status"], "cancelled")
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"], 0)

    def test_only_manager_can_approve(self):
        st, j, _ = self.c.post("/api/v2/team/invite", {"email": f"sp{time.time_ns()}@ap.example", "role": "salesperson"})
        sp = Client(BASE); sp.post("/api/v2/auth/accept-invite", {"token": j["invite_link"].split("/join/")[1], "name": "Sam", "password": "another good password"})
        me = sp.get("/api/v2/auth/me")[1]; sp.csrf = me["csrf"]
        self.assertEqual(sp.post(f"/api/v2/drafts/{self.email['id']}/approve", {})[0], 403)
        self.assertEqual(sp.post(f"/api/v2/drafts/{self.email['id']}/reject", {})[0], 403)
        self.assertEqual(self.status(self.email["id"])["status"], "pending")
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"], 0)
        self.assertEqual(sp.post(f"/api/v2/drafts/{self.email['id']}/edit", {"body": "Edited by sales\n\n1 Main St unsubscribe"})[0], 200)   # sales may edit, not approve

    def test_approve_in_window_delivers_to_test_outbox_and_sets_metrics(self):
        t_lead = db.one("SELECT created_at FROM leads WHERE id=?", (self.lid,))["created_at"]
        config.set_fixed_now(t_lead + 90)
        st, j, _ = self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})
        self.assertEqual((st, j["result"]["status"]), (200, "sent"), j)
        ob = self.c.get("/api/v2/outbox")[1]["outbox"]
        self.assertEqual(len(ob), 1); self.assertEqual(ob[0]["sink"], "test-outbox"); self.assertEqual(ob[0]["channel"], "email")
        d = self.c.get(f"/api/v2/leads/{self.lid}")[1]
        self.assertEqual(d["lead"]["status"], "sent"); self.assertEqual(d["lead"]["first_response_at"], t_lead + 90)
        self.assertEqual([f["day"] for f in d["followups"]], [1, 3, 7])
        self.assertEqual(self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})[0], 409)       # can't approve twice / double send
        m = self.c.get("/api/v2/metrics")[1]                                                             # real lead => counted
        self.assertEqual(m["first_response"]["median_seconds"], 90); self.assertEqual(m["drafts"]["sent"], 1); self.assertEqual(m["drafts"]["approved_as_written"], 1)
        aud = [a["action"] for a in self.c.get("/api/v2/audit")[1]["audit"]]
        for a in ("lead.received", "draft.created", "draft.approved", "draft.sent"): self.assertIn(a, aud)

    def test_send_window_9am_to_8pm_local(self):
        cases = [(pt(2026, 9, 29, 8, 59), False), (pt(2026, 9, 29, 9, 0), True), (pt(2026, 9, 29, 19, 59), True), (pt(2026, 9, 29, 20, 0), False), (pt(2026, 9, 29, 23, 30), False), (pt(2026, 9, 29, 3, 0), False)]
        for ts, ok in cases:
            self.assertEqual(timeutil.in_window(ts, "America/Los_Angeles"), ok, timeutil.fmt(ts, "America/Los_Angeles"))
        # tenant timezone matters: 10 PM Pacific is 1 AM Eastern: both closed; 7 PM Pacific is open in PT but closed in ET
        ts = pt(2026, 9, 29, 19, 0)
        self.assertTrue(timeutil.in_window(ts, "America/Los_Angeles")); self.assertFalse(timeutil.in_window(ts, "America/New_York"))
        # after-hours approve => scheduled, NOT sent; next tick before open => still not sent; at 9:00 AM => sent
        config.set_fixed_now(pt(2026, 9, 29, 21, 30))
        st, j, _ = self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})
        self.assertEqual(j["result"]["status"], "scheduled")
        self.assertEqual(j["result"]["scheduled_for"], pt(2026, 9, 30, 9, 0))
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox")["n"] - 0, db.one("SELECT COUNT(*) n FROM outbox")["n"])
        n0 = db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"]
        config.set_fixed_now(pt(2026, 9, 30, 6, 0)); service.run_due()
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"], n0)
        self.assertEqual(self.status(self.email["id"])["status"], "scheduled")
        config.set_fixed_now(pt(2026, 9, 30, 9, 1)); r = service.run_due()
        self.assertEqual(self.status(self.email["id"])["status"], "sent"); self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"], n0 + 1)

    def test_narrowed_window_setting_and_cannot_widen(self):
        self.assertEqual(self.c.post("/api/v2/settings", {"window": [8, 21]})[0], 400)
        self.assertEqual(self.c.post("/api/v2/settings", {"window": [10, 18]})[0], 200)
        config.set_fixed_now(pt(2026, 9, 29, 19, 0))
        self.assertEqual(self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})[1]["result"]["status"], "scheduled")

    def test_expired_approval_is_not_sent(self):
        config.set_fixed_now(pt(2026, 9, 29, 21, 0))
        self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})
        config.set_fixed_now(pt(2026, 10, 1, 10, 0)); service.run_due()
        self.assertEqual(self.status(self.email["id"])["status"], "expired")

    def test_sms_held_without_consent_and_released_with_documented_consent(self):
        self.assertEqual(self.sms["status"], "held_consent")
        st, j, _ = self.c.post(f"/api/v2/drafts/{self.sms['id']}/approve", {})
        self.assertEqual(st, 409); self.assertIn("consent", j["error"])
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE channel='sms' AND tenant_id=?", (self.tid,))["n"], 0)
        self.assertEqual(self.c.post(f"/api/v2/leads/{self.lid}/action", {"action": "record_consent", "note": "ok"})[0], 400)   # needs a real note
        self.assertEqual(self.c.post(f"/api/v2/leads/{self.lid}/action", {"action": "record_consent", "note": "Checked the text-consent box on the website form 9/29"})[0], 200)
        self.assertEqual(self.status(self.sms["id"])["status"], "pending")
        st, j, _ = self.c.post(f"/api/v2/drafts/{self.sms['id']}/approve", {})
        self.assertEqual(j["result"]["status"], "sent")
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE channel='sms' AND tenant_id=?", (self.tid,))["n"], 1)

    def test_sms_consent_removed_after_approval_blocks_delivery(self):
        db.run("UPDATE leads SET sms_consent=1, sms_consent_text='x' WHERE id=?", (self.lid,))
        db.run("UPDATE drafts SET status='pending', hold_reason=NULL WHERE id=?", (self.sms["id"],))
        config.set_fixed_now(pt(2026, 9, 29, 21, 0))
        self.c.post(f"/api/v2/drafts/{self.sms['id']}/approve", {})
        db.run("UPDATE leads SET sms_consent=0 WHERE id=?", (self.lid,))
        config.set_fixed_now(pt(2026, 9, 30, 9, 5)); service.run_due()
        self.assertEqual(self.status(self.sms["id"])["status"], "held_consent")
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE channel='sms' AND tenant_id=?", (self.tid,))["n"], 0)

    def test_stop_rules(self):
        # a sent lead: followups exist. STOP => everything cancelled, nothing more can be approved
        self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})
        st, j, _ = self.c.post(f"/api/v2/leads/{self.lid}/reply", {"text": "please stop texting me"})
        self.assertTrue(j["opted_out"])
        d = self.c.get(f"/api/v2/leads/{self.lid}")[1]
        self.assertEqual(d["lead"]["status"], "stopped"); self.assertTrue(all(f["status"] == "stopped" for f in d["followups"]))
        self.assertEqual(self.c.post(f"/api/v2/drafts/{self.sms['id']}/approve", {})[0], 409)
        config.set_fixed_now(pt(2026, 10, 3, 11)); before = db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"]
        service.run_due()
        self.assertEqual(db.one("SELECT COUNT(*) n FROM drafts WHERE lead_id=? AND kind='followup'", (self.lid,))["n"], 0)
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"], before)
        self.assertEqual(self.c.post(f"/api/v2/leads/{self.lid}/action", {"action": "record_consent", "note": "trying to override an opt-out"})[0], 409)

    def test_customer_reply_and_appointment_stop_followups_and_staff_takeover(self):
        for name, act in (("reply", lambda l: self.c.post(f"/api/v2/leads/{l}/reply", {"text": "Sounds good, Saturday works"})),
                          ("appt", lambda l: self.c.post("/api/v2/appointments", {"lead_id": l, "start": config.now() + 3 * 86400})),
                          ("staff", lambda l: self.c.post(f"/api/v2/leads/{l}/action", {"action": "staff"}))):
            st, j, _ = post_adf(self.c, self.tid, self.secret, H.adf(email=f"{name}{time.time_ns()}@example.com"))
            lid = j["lead_id"]
            e = [d for d in self.c.get(f"/api/v2/leads/{lid}")[1]["drafts"] if d["channel"] == "email"][0]
            self.c.post(f"/api/v2/drafts/{e['id']}/approve", {})
            self.assertIn(act(lid)[0], (200, 201))
            d = self.c.get(f"/api/v2/leads/{lid}")[1]
            self.assertTrue(all(f["status"] == "stopped" for f in d["followups"]), name)
        config.set_fixed_now(pt(2026, 10, 12, 11)); service.run_due()
        self.assertEqual(db.one("SELECT COUNT(*) n FROM drafts WHERE tenant_id=? AND kind='followup'", (self.tid,))["n"], 0)

    def test_followups_are_drafted_never_auto_sent(self):
        self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})
        config.set_fixed_now(pt(2026, 9, 30, 11)); service.run_due()          # Day 1 due at 10:00
        fu = [d for d in self.c.get(f"/api/v2/leads/{self.lid}")[1]["drafts"] if d["kind"] == "followup"][0]
        self.assertEqual((fu["status"], fu["day"]), ("pending", 1))
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"], 1)      # only the approved first reply
        self.assertEqual(self.c.post(f"/api/v2/drafts/{fu['id']}/approve", {})[1]["result"]["status"], "sent")

    def test_price_change_forces_regenerate_before_approval(self):
        H.write_inventory(self.tid, [H.unit(price=21500.0), H.unit("1TESTVIN0000000002", "T101", "Equinox", "RS", 31990.0)])
        st, j, _ = self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})
        self.assertEqual(st, 409); self.assertIn("changed", j["error"])
        self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"], 0)
        self.assertEqual(self.c.post(f"/api/v2/drafts/{self.email['id']}/regenerate", {})[0], 200)
        e2 = self.status(self.email["id"]); self.assertIn("$21,500", e2["body"]); self.assertNotIn("$22,019", e2["body"])
        self.assertEqual(self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})[1]["result"]["status"], "sent")

    def test_edit_and_reject_and_missing_postal_address(self):
        self.assertEqual(self.c.post(f"/api/v2/drafts/{self.email['id']}/edit", {"body": "Hello Casey, we have it. Stop by!\n\n1 Main St unsubscribe"})[0], 200)
        self.assertTrue(self.status(self.email["id"])["edited"])
        self.assertEqual(self.c.post(f"/api/v2/drafts/{self.sms['id']}/edit", {"body": "x" * 700})[0], 400)
        self.assertEqual(self.c.post(f"/api/v2/drafts/{self.email['id']}/reject", {})[0], 200)
        self.assertEqual(self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})[0], 409)
        # a tenant with no postal address can't approve a real-lead email
        c2 = Client(BASE); st, j, _ = c2.signup(f"noaddr{time.time_ns()}@ap.example", "No Address Motors"); tid2 = j["tenant_id"]; sec2 = j["intake_secret"]
        H.write_inventory(tid2, [H.unit()])
        st, jj, _ = post_adf(c2, tid2, sec2, H.adf(email=f"q{time.time_ns()}@example.com"))
        e = [d for d in c2.get(f"/api/v2/leads/{jj['lead_id']}")[1]["drafts"] if d["channel"] == "email"][0]
        self.assertIn("POSTAL ADDRESS REQUIRED", e["body"])
        st, j3, _ = c2.post(f"/api/v2/drafts/{e['id']}/approve", {})
        self.assertEqual(st, 409); self.assertIn("postal address", j3["error"])

    def test_real_providers_stay_off_until_configured_and_test_leads_never_leave(self):
        # real lead, provider unset => approved but NOT delivered, flagged requires-setup
        saved = os.environ.pop("DEALERBOT_EMAIL_PROVIDER")
        try:
            self.assertEqual(providers.status()["email"]["state"], "requires_setup")
            st, j, _ = self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {})
            self.assertEqual(j["result"]["status"], "approved"); self.assertTrue(j["result"]["requires_setup"])
            self.assertEqual(db.one("SELECT COUNT(*) n FROM outbox WHERE tenant_id=?", (self.tid,))["n"], 0)
            # credentials present but master switch off => still nothing
            os.environ.update(DEALERBOT_EMAIL_PROVIDER="resend", DEALERBOT_RESEND_API_KEY="re_test", DEALERBOT_EMAIL_FROM="hi@example.com")
            self.assertEqual(service.deliver(self.email["id"])["status"], "approved")
            self.assertIn("switched off", providers.resolve("email", False)[1])
            # test leads are forced to the fake sink even with a real provider configured + enabled
            os.environ["DEALERBOT_SENDING_ENABLED"] = "1"
            prov, why = providers.resolve("email", True)
            self.assertEqual(prov.name, "test-outbox")
            prov2, _ = providers.resolve("email", False); self.assertEqual(prov2.name, "resend")
            st, j, _ = self.c.post("/api/v2/leads/test", {}); tl = j["lead_id"]
            te = [d for d in self.c.get(f"/api/v2/leads/{tl}")[1]["drafts"] if d["channel"] == "email"][0]
            self.assertEqual(self.c.post(f"/api/v2/drafts/{te['id']}/approve", {})[1]["result"]["provider"], "test-outbox")
        finally:
            for k in ("DEALERBOT_RESEND_API_KEY", "DEALERBOT_EMAIL_FROM", "DEALERBOT_SENDING_ENABLED"): os.environ.pop(k, None)
            os.environ["DEALERBOT_EMAIL_PROVIDER"] = saved

    def test_delivery_failure_retries_then_fails(self):
        class Boom(providers.Provider):
            name, channel = "boom", "email"
            def configured(self): return True
            def send(self, m): raise providers.ProviderError("boom")
        orig = providers.resolve
        providers.resolve = lambda ch, t: (Boom(), "ok")
        # BDC permission tiers (added Oct 9 2026): a REAL provider only sends when the store turned on manager-approved sending
        # for that category. This test is about retries, so it turns that tier on directly (the API refuses while no provider is connected).
        from dealerbot.bdc import model as BM
        tiers = BM.settings(self.tid)["tiers"]; tiers["first_response"]["manager_approved_send"] = True
        db.run("UPDATE bdc_settings SET tiers=? WHERE tenant_id=?", (json.dumps(tiers), self.tid))
        try:
            for i in range(3):
                r = self.c.post(f"/api/v2/drafts/{self.email['id']}/approve", {}) if i == 0 else (200, {"result": service.deliver(self.email["id"])}, None)
            self.assertEqual(self.status(self.email["id"])["status"], "failed")
            self.assertEqual(db.one("SELECT COUNT(*) n FROM messages WHERE tenant_id=? AND direction='out'", (self.tid,))["n"], 0)
        finally:
            providers.resolve = orig

# =========================================================================================================
class TestMetricsOnboardingChecklist(Base):
    def test_empty_state_for_new_tenant(self):
        c = Client(BASE); c.signup(f"empty{time.time_ns()}@m.example", "Empty Motors")
        m = c.get("/api/v2/metrics")[1]
        self.assertTrue(m["empty"]); self.assertEqual(m["leads"], 0)
        for k in ("first_response", "replies", "appointments", "drafts"): self.assertIsNone(m[k])     # None, never a fake zero-ish placeholder
        self.assertEqual(c.get("/api/v2/leads")[1]["leads"], [])
        self.assertEqual(c.get("/api/v2/drafts")[1]["drafts"], [])
        self.assertFalse(c.get("/api/v2/pricing")[1]["available"])
        self.assertEqual(c.get("/api/v2/inventory")[1]["total"], 0)

    def test_checklist_states(self):
        c, tid, secret = setup_tenant(f"chk{time.time_ns()}@m.example", "Checklist Motors")
        for k in list(os.environ):
            pass
        saved = {k: os.environ.pop(k) for k in ("DEALERBOT_EMAIL_PROVIDER", "DEALERBOT_SMS_PROVIDER")}
        try:
            items = {i["key"]: i for i in c.get("/api/v2/checklist")[1]["items"]}
            self.assertEqual(items["lead_source"]["state"], "requires_setup")
            for k in ("email", "email_domain", "sms", "social", "crm"): self.assertEqual(items[k]["state"], "requires_setup", k)
            self.assertEqual(items["store_details"]["state"], "connected")
            c.post("/api/v2/leads/test", {})
            self.assertEqual({i["key"]: i for i in c.get("/api/v2/checklist")[1]["items"]}["lead_source"]["state"], "requires_setup")   # test lead != real source
            post_adf(c, tid, secret, H.adf(email="real@example.com"))
            self.assertEqual({i["key"]: i for i in c.get("/api/v2/checklist")[1]["items"]}["lead_source"]["state"], "connected")
            c.post("/api/v2/settings", {"email_domain_confirmed": True})
            self.assertEqual({i["key"]: i for i in c.get("/api/v2/checklist")[1]["items"]}["email_domain"]["state"], "connected")
        finally:
            os.environ.update(saved)
        self.assertEqual({i["key"]: i for i in c.get("/api/v2/checklist")[1]["items"]}["email"]["state"], "test_only")

    def test_metrics_from_real_activity_only(self):
        c, tid, secret = setup_tenant(f"met{time.time_ns()}@m.example", "Metrics Motors")
        ids = []
        for i, delay in enumerate((60, 120, 600)):
            config.set_fixed_now(pt(2026, 9, 29, 11) + i * 1000)
            st, j, _ = post_adf(c, tid, secret, H.adf(email=f"m{i}{time.time_ns()}@example.com")); ids.append(j["lead_id"])
            e = [d for d in c.get(f"/api/v2/leads/{j['lead_id']}")[1]["drafts"] if d["channel"] == "email"][0]
            config.set_fixed_now(pt(2026, 9, 29, 11) + i * 1000 + delay)
            c.post(f"/api/v2/drafts/{e['id']}/approve", {})
        c.post(f"/api/v2/leads/{ids[0]}/reply", {"text": "great, thanks"})
        c.post("/api/v2/appointments", {"lead_id": ids[1], "start": config.now() + 86400})
        c.post("/api/v2/leads/test", {})
        m = c.get("/api/v2/metrics")[1]
        self.assertEqual(m["leads"], 3); self.assertEqual(m["test_leads_excluded"], 1)
        self.assertEqual(m["first_response"]["median_seconds"], 120); self.assertEqual(m["first_response"]["answered"], 3)
        self.assertEqual(m["replies"], {"leads_contacted": 3, "leads_replied": 1})
        self.assertEqual(m["appointments"]["set"], 1); self.assertEqual(m["drafts"]["sent"], 3)
        self.assertNotIn("roi", json.dumps(m).lower())

    def test_inventory_and_pricing_endpoints(self):
        c, tid, _ = setup_tenant(f"inv{time.time_ns()}@m.example", "Inventory Motors")
        inv = c.get("/api/v2/inventory")[1]
        self.assertEqual(inv["total"], 3); self.assertEqual(inv["captured_at"], "2026-09-29T12:00:00-05:00")
        self.assertNotIn("fingerprint", json.dumps(inv))
        self.assertEqual(c.get("/api/v2/inventory?q=equinox")[1]["total"], 1)
        eng = H.engine
        comp_units = [H.unit("2COMP0000000000001", "C1", "Trax", "LT", 22999.0)]
        eng.atomic_write(os.path.join(eng.tenant_dir(tid), "competitors", "rival-chevrolet.json"), {"store": {"name": "Rival Chevrolet", "website_url": "https://www.rival.example/"}, "captured_at": "2026-09-29T12:05:00-05:00", "units": comp_units})
        own = eng.read_json(os.path.join(eng.tenant_dir(tid), "inventory.json"))
        m = eng.compute_matches(own, {"units": comp_units}, "Inventory Motors", "Rival Chevrolet"); m["competitor_id"] = "rival-chevrolet"
        eng.atomic_write(os.path.join(eng.tenant_dir(tid), "matches.json"), {"tenant": tid, "generated_at": "2026-09-29T12:06:00-05:00", "competitors": [m]})
        pr = c.get("/api/v2/pricing")[1]
        self.assertTrue(pr["available"]); comp = pr["competitors"][0]
        self.assertEqual(comp["captured_at"], "2026-09-29T12:05:00-05:00"); self.assertEqual(comp["priced_pairs"], 1)
        p = comp["pairs"][0]; self.assertEqual((p["own_price"], p["competitor_price"], p["gap"]), (22019.0, 22999.0, 980.0))
