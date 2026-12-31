"""#346 / docs/46 §9.2 and §9.5 RAS-D01..D05 on a provisional SECDED fixture. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ras_contract as ras

SECDED = dict(id="PRT-1", protectedRefs=["mem.line"], codeKind="SECDED", dataBits=64, checkBits=8,
              guaranteedDetection=2, guaranteedCorrection=1, anchorRef="ANC-RAS", layoutRef="LAY-1")


def inj(positions, point="after_store", target="PRT-1"):
    return dict(id="INJ", targetRef=target, bitPositions=positions, point=point)


def codes(findings):
    return [f["code"] for f in findings]


R = ras
P = dict(dataBits=64, checkBits=8, guaranteedCorrection=1, guaranteedDetection=2)
EXP = dict(correctedValue="A", syndromeClass="single", notification="none", log="ce")


def run(bits, exp=None, obs=None, **inj):
    return R.compare_run(P, dict(targetRef="t", bitPositions=bits, **inj), exp, obs)


class RasContract(unittest.TestCase):
    def test_invalid_syndrome_evidence_cannot_pass(self):
        exp = {name: "x" for name in ras.ASPECTS}
        table = [dict(syndromeClass=[], classification="corrected", weight=1)]
        result = ras.evaluate_case(SECDED, inj([1]), error_classes=table, expectations=exp, observed=exp)
        self.assertIn("SYNDROME_MISSING", codes(result["findings"]))
        self.assertEqual(result["verdict"], "unknown")
        rows = (dict(syndromeClass="S", classification="corrected", weight=2) for _ in range(1))
        self.assertIn("SYNDROME_CLASS_MISMATCH", codes(ras.check_error_classes(SECDED, rows, 2)))

    def test_invalid_guarantee_and_duplicate_bits_cannot_pass(self):
        exp = {name: 'x' for name in ras.ASPECTS}
        invalid = dict(SECDED, guaranteedCorrection=3, guaranteedDetection=2)
        self.assertEqual(ras.guarantee_for_weight(invalid, 1), 'unknown')
        self.assertEqual(ras.evaluate_case(invalid, inj([1]), expectations=exp, observed=exp)['verdict'], 'unknown')
        self.assertEqual(ras.evaluate_case(SECDED, inj([1, 1]), expectations=exp, observed=exp)['verdict'], 'unknown')

    def test_d01_one_bit_is_corrected_including_check_bit(self):
        layout = ["data"] * 64 + ["check"] * 8
        for pos, kinds in (([3], ["data"]), ([66], ["check"])):
            r = ras.evaluate_case(SECDED, inj(pos), layout=layout)
            self.assertEqual((r["guarantee"], r["weight"], r["bitKinds"]), ("corrected", 1, kinds))
        r = ras.evaluate_case(SECDED, inj([66]))
        self.assertEqual((r["guarantee"], r["weight"], r["bitKinds"]), ("corrected", 1, "unknown"))
        r = ras.evaluate_case(dict(SECDED, layoutRef="unknown"), inj([66]), layout=layout)
        self.assertEqual((r["guarantee"], r["bitKinds"]), ("corrected", "unknown"))

    def test_d02_two_bits_detected_not_corrected(self):
        layout = ["data"] * 64 + ["check"] * 8
        r = ras.evaluate_case(SECDED, inj([3, 66]), layout=layout)
        self.assertEqual((r["guarantee"], r["bitKinds"]), ("detected_uncorrectable", ["check", "data"]))
        r = ras.evaluate_case(SECDED, inj([3, 66]), layout=["data"] * 70)
        self.assertEqual(r["bitKinds"], "unknown")

    def test_d03_three_or_more_not_guaranteed(self):
        r = ras.evaluate_case(SECDED, inj([1, 2, 3]), expectations=dict(correction="none"), observed=dict(correction="none"))
        self.assertEqual((r["guarantee"], r["scope"], r["verdict"]), ("outside_guarantee", "outside_guarantee", "unknown"))

    def test_d04_scrub_write_priority_undefined_unless_stated(self):
        self.assertEqual(ras.scrub_write_priority(None), dict(status="undefined", winner=None))
        self.assertEqual(ras.scrub_write_priority("write")["winner"], "write")
        with self.assertRaises(ValueError):
            ras.scrub_write_priority("both")

    def test_d05_injection_observation_mismatch(self):
        r = ras.evaluate_case(SECDED, inj([1]), observe_point="before_store")
        self.assertIn("INJECTION_OBSERVATION_MISMATCH", codes(r["findings"]))
        self.assertEqual(r["verdict"], "fail")

    def test_guarantee_not_inferred_from_code_kind(self):
        bare = dict(SECDED, guaranteedDetection=None, guaranteedCorrection=None)
        self.assertEqual(ras.evaluate_case(bare, inj([1]))["guarantee"], "unknown")
        self.assertIn("GUARANTEE_UNSPECIFIED", codes(ras.check_protection(bare)))
        self.assertEqual(ras.guarantee_for_weight(bare, 0), "no_error")

    def test_injection_range_target_and_duplicates(self):
        self.assertIn("BIT_OUT_OF_RANGE", codes(ras.evaluate_case(SECDED, inj([72]))["findings"]))
        self.assertEqual(ras.evaluate_case(SECDED, inj([72]))["verdict"], "unknown")
        self.assertIn("DUPLICATE_BIT_POSITION", codes(ras.evaluate_case(SECDED, inj([1, 1]))["findings"]))
        self.assertIn("TARGET_NOT_PROTECTED", codes(ras.evaluate_case(SECDED, inj([1], target="other"))["findings"]))
        self.assertIn("TARGET_NOT_PROTECTED", codes(ras.evaluate_case(SECDED, inj([1], target="mem.line"))["findings"]))
        self.assertEqual(codes(ras.evaluate_case(SECDED, inj([1]))["findings"]), [])
        self.assertIn("INJECTION_POINT_UNKNOWN", codes(ras.evaluate_case(SECDED, inj([1], point=None))["findings"]))
        self.assertIn("BAD_BIT_POSITIONS", codes(ras.evaluate_case(SECDED, inj(["a"]))["findings"]))

    def test_syndrome_classification_check(self):
        table = [dict(syndromeClass="S1", classification="corrected", weight=1),
                 dict(syndromeClass="S2", classification="corrected", weight=2)]
        self.assertEqual(codes(ras.check_error_classes(SECDED, table, 2)), ["SYNDROME_CLASS_MISMATCH"])
        self.assertEqual(ras.check_error_classes(SECDED, table, 1), [])
        self.assertEqual(ras.check_error_classes(SECDED, table, 3), [])
        dup = table + [dict(syndromeClass="S1", classification="detected_uncorrectable")]
        self.assertIn("SYNDROME_CONFLICT", codes(ras.check_error_classes(SECDED, dup)))
        bad = [dict(syndromeClass="S", classification="x")]
        self.assertIn("CLASSIFICATION_UNKNOWN", codes(ras.check_error_classes(SECDED, bad)))

    def test_aspects_are_separate_and_unknown_without_expectation(self):
        r = ras.evaluate_case(SECDED, inj([1]), expectations=dict(correction="corrected", irq="none"),
                              observed=dict(correction="corrected", irq="raised"))
        self.assertEqual(r["aspects"]["correction"]["status"], "match")
        self.assertEqual(r["aspects"]["irq"]["status"], "mismatch")
        self.assertEqual(r["aspects"]["poison"]["status"], "unknown")
        self.assertEqual(r["verdict"], "fail")

    def test_pass_requires_every_aspect_expected_and_matched(self):
        exp = {name: "x" for name in ras.ASPECTS}
        self.assertEqual(ras.evaluate_case(SECDED, inj([1]), expectations=exp, observed=exp)["verdict"], "pass")
        partial = dict(exp)
        del partial["retry"]
        self.assertEqual(ras.evaluate_case(SECDED, inj([1]), expectations=partial, observed=exp)["verdict"], "unknown")
        self.assertEqual(ras.evaluate_case(SECDED, inj([1]), expectations=exp)["verdict"], "unknown")

    def test_zero_bit_control_and_profile_differences(self):
        self.assertEqual(ras.evaluate_case(SECDED, inj([]))["guarantee"], "no_error")
        parity = dict(SECDED, codeKind="parity", checkBits=1, guaranteedDetection=1, guaranteedCorrection=0)
        self.assertEqual(ras.evaluate_case(parity, inj([1]))["guarantee"], "detected_uncorrectable")
        self.assertEqual(ras.evaluate_case(parity, inj([1, 2]))["guarantee"], "outside_guarantee")

    def test_protection_structure(self):
        bad = dict(SECDED, dataBits=0, protectedRefs=[], guaranteedCorrection=3, guaranteedDetection=2)
        c = codes(ras.check_protection(bad))
        for code in ("BAD_WIDTH", "PROTECTED_REFS_MISSING", "CORRECTION_EXCEEDS_DETECTION"):
            self.assertIn(code, c)
        self.assertEqual(ras.check_protection(SECDED), [])


class RasCompare(unittest.TestCase):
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

    def test_applicability_is_independent_of_recorded_fault_evidence(self):
        injection = dict(targetRef="t", bitPositions=[3], snapshot="s", profile="p")
        no_run = R.compare_set(P, [dict(injection=injection, expected=EXP)], snapshot="s", profile="p")["injections"][0]
        self.assertEqual((no_run["applicability"], no_run["execution"]), ("applicable", "notRecorded"))
        observed = dict(EXP, injectedBits=[3], snapshot="s", profile="p")
        current = R.compare_run(P, injection, EXP, observed, snapshot="s", profile="p")
        self.assertEqual((current["applicability"], current["execution"]), ("applicable", "recorded"))
        old = R.compare_run(P, injection, EXP, dict(observed, snapshot="old"), snapshot="s", profile="p")
        self.assertEqual((old["applicability"], old["execution"]), ("applicable", "stale"))
        self.assertTrue(all(r["status"] == "unknown" for r in old["rows"]))
        unpinned = R.compare_run(P, injection, EXP, dict(EXP, injectedBits=[3]), snapshot="s", profile="p")
        self.assertEqual(unpinned["execution"], "unknown")
        self.assertTrue(all(r["status"] == "unknown" for r in unpinned["rows"]))
        outside = R.compare_run(P, dict(injection, bitPositions=[1, 2, 3]), None, None, snapshot="s", profile="p")
        self.assertEqual(outside["applicability"], "unknown")



if __name__ == "__main__":
    unittest.main()
