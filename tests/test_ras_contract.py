import sys, os, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ras_contract as R

P = dict(dataBits=64, checkBits=8, guaranteedCorrection=1, guaranteedDetection=2)
EXP = dict(correctedValue="A", syndromeClass="single", notification="none", log="ce")


def run(bits, exp=None, obs=None, **inj):
    return R.compare_run(P, dict(targetRef="t", bitPositions=bits, **inj), exp, obs)


class T(unittest.TestCase):
    def test_d01_single_corrected(self):
        r = run([3], EXP, dict(EXP, injectedBits=[3]))
        self.assertEqual(r["expectedClass"], "corrected")
        self.assertTrue(all(x["status"] == "match" for x in r["rows"]))

    def test_d02_double_detected_and_mismatch(self):
        r = run([3, 9], dict(EXP, syndromeClass="double"), dict(EXP, injectedBits=[3, 9]))
        self.assertEqual(r["expectedClass"], "detected")
        self.assertEqual({x["aspect"]: x["status"] for x in r["rows"]}["syndromeClass"], "mismatch")

    def test_d03_out_of_guarantee_is_unknown(self):
        r = run([1, 2, 3], EXP, dict(EXP))
        self.assertEqual(r["expectedClass"], "out_of_guarantee")
        self.assertTrue(all(x["status"] == "unknown" for x in r["rows"] if x["aspect"] != "injectedBits"))

    def test_d05_point_mismatch(self):
        r = run([3], EXP, dict(EXP, observePoint="after_store"), injectPoint="before_store")
        self.assertIn("POINT_MISMATCH", [f["code"] for f in r["findings"]])
        self.assertEqual(r["rows"][1]["status"], "unknown")

    def test_missing_is_unknown_not_match(self):
        r = run([3], None, None)
        self.assertEqual(r["rows"][1]["status"], "unknown")

    def test_undeclared_guarantee_unknown(self):
        self.assertEqual(R.classify_weight({}, 1), "unknown")
        self.assertEqual(R.classify_weight({}, 0), "none")

    def test_bad_bits(self):
        self.assertEqual(R.check_injection(P, dict(bitPositions=[1, 1]))[0]["code"], "DUPLICATE_BIT")
        self.assertEqual(R.check_injection(P, dict(bitPositions=[72]))[0]["code"], "BIT_OUT_OF_RANGE")
        self.assertEqual(R.check_injection(P, dict(bitPositions="x"))[0]["code"], "BAD_BITS")
        self.assertEqual(R.check_injection({}, dict(bitPositions=[1]))[0]["code"], "UNKNOWN_WIDTH")
        r = run("x")
        self.assertTrue(all(x["status"] == "unknown" for x in r["rows"]))

    def test_control_separated(self):
        s = R.compare_set(P, [dict(injection=dict(targetRef="t", bitPositions=[]), expected=dict(log="none"),
                                   observed=dict(log="none", injectedBits=[])),
                              dict(injection=dict(targetRef="t", bitPositions=[3]))])
        self.assertEqual((len(s["controls"]), len(s["injections"])), (1, 1))
        self.assertEqual(s["controls"][0]["expectedClass"], "none")

    def test_stale_snapshot_profile(self):
        r = R.compare_run(P, dict(targetRef="t", bitPositions=[3], snapshot="s1", profile="p"), EXP,
                          dict(EXP, injectedBits=[3]), snapshot="s2", profile="p")
        self.assertTrue(r["stale"])
        self.assertTrue(all(x["status"] == "unknown" for x in r["rows"]))


if __name__ == "__main__":
    unittest.main()
