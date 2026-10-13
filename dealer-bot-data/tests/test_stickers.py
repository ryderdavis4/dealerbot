"""Window-sticker parsing and the STRICT option-for-option match (no MSRP normalization, no guessing)."""
import unittest, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dealerbot.pricing import stickers as ST
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "gm_label_sample.pdf")

def lab(title, lines, engine="ENGINE: 5.3L ECOTEC3 V8", trans="TRANSMISSION: 10-SPEED AUTO", ext="SUMMIT WHITE"):
    return {"ok": True, "title": title, "engine": engine, "transmission": trans, "exterior": ext, "rpo": [],
            "lines": [{"text": t, "price": p, "kind": k, "includes": []} for t, p, k in lines]}

class Stickers(unittest.TestCase):
    def test_parse_real_gm_label_checksums(self):
        p = ST.parse_pdf(FIX)
        self.assertTrue(p["ok"], p["why"]); self.assertEqual(p["title"], "2026 LYRIQ LUXURY")
        self.assertEqual(p["base_msrp"], 59200.0); self.assertEqual(p["total_options"], 5579.0)
        self.assertEqual(round(sum(i["price"] or 0 for i in p["lines"]), 2), p["total_options"])
        names = [i["text"] for i in p["lines"]]
        self.assertIn("STELLAR BLACK METALLIC", names); self.assertIn("WHEEL LOCKS (DEALER INSTALLED)", names)
        fl = next(i for i in p["lines"] if i["text"].startswith("FLOOR LINER PACKAGE"))
        self.assertEqual(fl["price"], 425.0); self.assertIn("INTEGRATED CARGO LINER", fl["includes"])
        self.assertEqual(next(i for i in p["lines"] if i["text"] == "STELLAR BLACK METALLIC")["kind"], "paint")
        self.assertGreater(len(p["rpo"]), 50)

    def test_exact_match_only_when_every_line_matches(self):
        a = lab("2026 TRAX 1LT", [("SUNROOF PACKAGE", 895, "option"), ("LT CONVENIENCE PACKAGE", 595, "option")])
        b = lab("2026 TRAX 1LT", [("LT CONVENIENCE PACKAGE", 595, "option"), ("Sunroof  package", 895, "option")])
        c = ST.compare(a, b); self.assertEqual(c["status"], "exact"); self.assertEqual(c["label"], "Exact sticker match")
        b2 = lab("2026 TRAX 1LT", [("LT CONVENIENCE PACKAGE", 595, "option")])
        c = ST.compare(a, b2); self.assertEqual(c["status"], "differ"); self.assertEqual(c["differing_lines"], 1)
        self.assertEqual(c["only_yours"][0]["text"], "SUNROOF PACKAGE"); self.assertEqual(c["only_yours_priced"], 895)
        self.assertIn("1 option line differ", c["label"])

    def test_paint_rule_and_trim_powertrain(self):
        a = lab("2026 TRAX 1LT", [("SUMMIT WHITE", None, "paint")])
        b = lab("2026 TRAX 1LT", [], ext="MOSAIC BLACK")
        self.assertEqual(ST.compare(a, b)["status"], "exact")              # unpriced paint is not an option line
        a2 = lab("2026 TRAX 1LT", [("RADIANT RED TINTCOAT", 495, "paint")], ext="RADIANT RED TINTCOAT")
        self.assertEqual(ST.compare(a2, b)["status"], "differ")            # priced paint is
        self.assertEqual(ST.compare(lab("2026 TRAX 1LT", []), lab("2026 TRAX 2RS", []))["status"], "trim_differs")
        self.assertEqual(ST.compare(lab("2026 X LT", []), lab("2026 X LT", [], engine="ENGINE: TURBOMAX"))["status"], "powertrain_differs")
        self.assertEqual(ST.compare(lab("2026 X LT", [], trans="TRANSMISSION, 10-SPEED AUTO"), lab("2026 X LT", []))["status"], "exact")   # punctuation only
        self.assertEqual(ST.compare(lab("2026 X LT", [], engine=None), lab("2026 X LT", [], engine="Check EV tax"))["status"], "exact")       # not printed / junk -> not compared

    def test_wrapped_line_joins_learned_from_corpus(self):
        mk = lambda: {"lines": [{"text": "CALIFORNIA EMISSIONS", "price": 500, "amb": False, "includes": []}, {"text": "REQUIREMENT", "price": None, "amb": True, "includes": []}]}
        other = {"lines": [{"text": "PROPULSION", "price": 1, "amb": False, "includes": []}, {"text": "TRAILERING PROVISIONS", "price": None, "amb": True, "includes": []},
                           {"text": "X", "price": 1, "amb": False, "includes": []}]}
        other2 = {"lines": [{"text": "Y", "price": 1, "amb": False, "includes": []}, {"text": "TRAILERING PROVISIONS", "price": None, "amb": True, "includes": []}]}
        j = ST.learn_joins([mk(), mk(), other, other2])
        self.assertIn(("CALIFORNIA EMISSIONS", "REQUIREMENT"), j); self.assertFalse(any(l == "TRAILERING PROVISIONS" for _, l in j))
        self.assertEqual([i["text"] for i in ST.apply_joins(mk(), j)["lines"]], ["CALIFORNIA EMISSIONS REQUIREMENT"])

    def test_missing_sticker_label(self):
        self.assertEqual(ST.match_label(None, {"status": "ok", "parsed": {"ok": True}}), "No sticker — can't verify")
        self.assertEqual(ST.match_label({"status": "ok", "parsed": {"ok": False}}, {"status": "ok", "parsed": {"ok": True}}), "No sticker — can't verify")

if __name__ == "__main__":
    unittest.main()
