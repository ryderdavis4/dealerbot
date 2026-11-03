"""Sign-in codes (2FA): RFC 6238 / RFC 4226 vectors, the authenticator key is never returned or written in plaintext, and it is
isolated per store and per tool. Isolated temp data dir; no network; no vendor login; nothing is sent."""
import unittest, json, os, sys, time, glob, base64, hashlib, secrets
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H
from harness import Client, engine
os.environ["DEALERBOT_WL_DIR"] = os.path.join(H.TMP, "wl")
os.environ["DEALERBOT_SENDING_ENABLED"] = "0"
from dealerbot.wl import api as wl_api, store, crypto, workers, twofa

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
wl_api.boot(os.path.join(REPO, "seed", "wl"))
HTTPD, BASE = H.start_server()

def mk(name):
    c = Client(BASE)
    st, j, _ = c.post("/api/wl/signup", {"dealership_name": name, "rooftop_address": "1 Test St, Testville, TX", "gm_name": "Pat GM", "gm_email": f"gm{time.time_ns()}@t.example",
                                         "password": "correct horse battery", "role": "General Manager", "preset": "chevrolet"})
    assert st == 201, (st, j)
    return c, j["tid"], {"X-DB-Store-Token": j["store_token"]}

def new_secret():
    raw = secrets.token_bytes(20)
    b32 = base64.b32encode(raw).decode().rstrip("=")
    return raw, b32, " ".join(b32[i:i + 4] for i in range(0, len(b32), 4)).lower()   # the way vendors often display it

class Base(unittest.TestCase):
    def setUp(self): wl_api._rl.clear()

class RFC(unittest.TestCase):
    # RFC 6238 Appendix B (8 digits, T0 = 0, X = 30)
    SEEDS = {hashlib.sha1: b"12345678901234567890", hashlib.sha256: b"12345678901234567890123456789012",
             hashlib.sha512: b"1234567890123456789012345678901234567890123456789012345678901234"}
    VECTORS = [(59, "94287082", "46119246", "90693936"), (1111111109, "07081804", "68084774", "25091201"),
               (1111111111, "14050471", "67062674", "99943326"), (1234567890, "89005924", "91819424", "93441116"),
               (2000000000, "69279037", "90698825", "38618901"), (20000000000, "65353130", "77737706", "47863826")]
    def test_rfc6238_vectors(self):
        for t, s1, s256, s512 in self.VECTORS:
            for dg, want in ((hashlib.sha1, s1), (hashlib.sha256, s256), (hashlib.sha512, s512)):
                self.assertEqual(twofa.totp(self.SEEDS[dg], t, digits=8, digest=dg), want, (t, dg))
    def test_rfc4226_hotp_vectors(self):
        want = ["755224", "287082", "359152", "969429", "338314", "254676", "287922", "162583", "399871", "520489"]
        self.assertEqual([twofa.hotp(b"12345678901234567890", i) for i in range(10)], want)
    def test_six_digits_and_seconds_left(self):
        self.assertEqual(twofa.totp(self.SEEDS[hashlib.sha1], 59), "287082")
        self.assertEqual(twofa.seconds_left(59), 1); self.assertEqual(twofa.seconds_left(60), 30)
    def test_base32_setup_key_parsing(self):
        raw, b32, spaced = new_secret()
        self.assertEqual(twofa.decode_secret(spaced)[1], raw); self.assertEqual(twofa.decode_secret(b32 + "====")[1], raw)
        for bad in ("", "not a key!!", "ABCD", "1" * 40, "A" * 200, None, 12345):
            with self.assertRaises(twofa.TErr): twofa.decode_secret(bad)

class Secret(Base):
    def test_secret_never_in_responses_or_on_disk(self):
        raw, b32, spaced = new_secret()
        c, a, ha = mk("Tango Motors")
        st, j, _ = c.post(f"/api/wl/t/{a}/connections/vauto/twofa", {"method": "bot_totp", "totp_secret": spaced}, headers=ha)
        self.assertEqual(st, 200, j)
        tv = next(t for t in j["tools"] if t["id"] == "vauto")["twofa"]
        self.assertEqual(tv["method"], "bot_totp"); self.assertTrue(tv["key_saved"])
        blobs = [json.dumps(j)]
        for p in ("connections", "me", "dashboard", "actions"):
            blobs.append(json.dumps(c.get(f"/api/wl/t/{a}/{p}", headers=ha)[1]))
        st, r, _ = c.post(f"/api/wl/t/{a}/connections/vauto/twofa/test", {}, headers=ha); self.assertEqual(st, 200, r)
        blobs.append(json.dumps(r))
        self.assertEqual(set(r["test"]), {"code", "seconds_left", "period", "note"})
        self.assertRegex(r["test"]["code"], r"^\d{6}$"); self.assertTrue(1 <= r["test"]["seconds_left"] <= 30)
        now = time.time()
        self.assertIn(r["test"]["code"], {twofa.totp(raw, now + d) for d in (-30, 0, 30)})
        for b in blobs:
            for form in (b32, spaced, b32.lower(), base64.b64encode(raw).decode(), raw.hex()):
                self.assertNotIn(form, b)
        self.assertNotIn(r["test"]["code"], json.dumps(c.get(f"/api/wl/t/{a}/actions", headers=ha)[1]))   # code itself is not logged
        for fp in glob.glob(os.path.join(H.TMP, "**", "*"), recursive=True):
            if os.path.isfile(fp):
                with open(fp, "rb") as f: data = f.read()
                for form in (b32.encode(), b32.lower().encode(), spaced.encode(), raw, raw.hex().encode()):
                    self.assertNotIn(form, data, fp)
        self.assertEqual(crypto.open_(a, "vauto_totp")["secret"], b32)   # stored encrypted, recoverable only with this store's key

    def test_bad_key_rejected_and_not_echoed(self):
        c, a, ha = mk("Uniform Motors")
        bad = "THIS-IS-NOT!BASE32-" + secrets.token_hex(6)
        st, j, _ = c.post(f"/api/wl/t/{a}/connections/dms/twofa", {"method": "bot_totp", "totp_secret": bad}, headers=ha)
        self.assertEqual(st, 400); self.assertNotIn(bad, json.dumps(j))
        self.assertFalse(crypto.has(a, "dms_totp"))
        st, j, _ = c.post(f"/api/wl/t/{a}/connections/dms/twofa", {"method": "bot_totp"}, headers=ha)
        self.assertEqual(st, 400)   # option 2 needs a key

class Isolation(Base):
    def test_per_tenant_and_per_tool(self):
        raw, b32, _ = new_secret()
        c, a, ha = mk("Victor Motors"); _, b, hb = mk("Whiskey Motors")
        self.assertEqual(c.post(f"/api/wl/t/{a}/connections/vinsolutions/twofa", {"method": "bot_totp", "totp_secret": b32}, headers=ha)[0], 200)
        # B cannot read, test, change or remove A's key
        for p, body in (("connections/vinsolutions/twofa/test", {}), ("connections/vinsolutions/twofa", {"method": "trusted_device"}),
                        ("connections/vinsolutions/twofa/remove_key", {})):
            self.assertEqual(c.post(f"/api/wl/t/{a}/{p}", body, headers=hb)[0], 404, p)
        self.assertEqual(c.post(f"/api/wl/t/{a}/connections/vinsolutions/twofa/test", {})[0] in (403, 404), True)
        # B's own view has nothing saved; B testing its own slot finds nothing
        tb = next(t for t in c.get(f"/api/wl/t/{b}/connections", headers=hb)[1]["tools"] if t["id"] == "vinsolutions")["twofa"]
        self.assertFalse(tb["key_saved"]); self.assertIsNone(tb["method"])
        self.assertEqual(c.post(f"/api/wl/t/{b}/connections/vinsolutions/twofa/test", {}, headers=hb)[0], 404)
        # other tools of the same store are separate
        self.assertEqual(c.post(f"/api/wl/t/{a}/connections/vauto/twofa/test", {}, headers=ha)[0], 404)
        # ciphertext copied into another store, or into another tool slot, does not decrypt
        sa = store.read(a, "secrets.json"); store.write(b, "secrets.json", sa)
        with self.assertRaises(Exception): crypto.open_(b, "vinsolutions_totp")
        self.assertEqual(c.post(f"/api/wl/t/{b}/connections/vinsolutions/twofa/test", {}, headers=hb)[0], 404)
        s2 = dict(sa); s2["vauto_totp"] = s2["vinsolutions_totp"]; store.write(a, "secrets.json", s2)
        with self.assertRaises(Exception): crypto.open_(a, "vauto_totp")
        self.assertEqual(crypto.open_(a, "vinsolutions_totp")["secret"], b32)

    def test_choice_saved_per_tool_and_vendor_option_unavailable(self):
        raw, b32, _ = new_secret()
        c, a, ha = mk("Xray Motors")
        c.post(f"/api/wl/t/{a}/connections/vinsolutions/twofa", {"method": "trusted_device", "code_contact": "Pat Lee, BDC Manager"}, headers=ha)
        c.post(f"/api/wl/t/{a}/connections/vauto/twofa", {"method": "bot_totp", "totp_secret": b32}, headers=ha)
        st, j, _ = c.post(f"/api/wl/t/{a}/connections/dms/twofa", {"method": "vendor_access"}, headers=ha); self.assertEqual(st, 409)
        tv = {t["id"]: t["twofa"] for t in c.get(f"/api/wl/t/{a}/connections", headers=ha)[1]["tools"]}
        self.assertEqual((tv["vinsolutions"]["method"], tv["vauto"]["method"], tv["dms"]["method"]), ("trusted_device", "bot_totp", None))
        self.assertEqual(tv["vinsolutions"]["code_contact"], "Pat Lee, BDC Manager"); self.assertFalse(tv["vinsolutions"]["key_saved"])
        cat = c.get("/api/wl/connect-catalog")[1]["tools"][0]["twofa_options"]
        self.assertEqual([o["id"] for o in cat], ["trusted_device", "bot_totp", "vendor_access"])
        va = cat[2]; self.assertFalse(va["available"]); self.assertEqual(va["status"], "Not available yet")
        self.assertNotIn("partner of", va["body"].lower())
        self.assertIn("Requires approval from your store's IT or account admin and must follow the vendor's terms.", cat[1]["note"])
        # removing the key (or the tool's login) removes it for that tool only
        c.post(f"/api/wl/t/{a}/connections/vauto/twofa/remove_key", {}, headers=ha); self.assertFalse(crypto.has(a, "vauto_totp"))
        self.assertEqual(workers.sending_enabled(), False)

    def test_demo_store_cannot_save_keys(self):
        c = Client(BASE)
        _, _, b32 = new_secret()
        self.assertIn(c.post("/api/wl/t/example-motors/connections/vauto/twofa", {"method": "bot_totp", "totp_secret": b32})[0], (403, 404))

if __name__ == "__main__":
    unittest.main()
