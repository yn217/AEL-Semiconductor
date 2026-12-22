from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import soc_evaluation_fixture as sf

ART = {"rtl/a.sv": "logic [7:0] d;\nlogic [7:0] e;\n", "spec/s.md": "reset order\n"}
PATCHES = {"p1": {"find": "[7:0] d", "replace": "[6:0] d"}, "dup": {"find": "[7:0]", "replace": "x"}}


def mut(**kw):
    base = sf.freeze_baseline(ART)
    m = {"id": "M1", "baseDigest": base["artifactDigests"]["rtl/a.sv"], "targetArtifactRef": "rtl/a.sv",
         "patchRef": "p1", "expectedFindingRefs": ["F-W"], "negativeControlRef": "ctl",
         "category": "width_mismatch"}
    m.update(kw)
    return m


class T(unittest.TestCase):
    def setUp(self):
        self.base = sf.freeze_baseline(ART)

    def test_baseline_stable_and_changes(self):
        self.assertEqual(self.base, sf.freeze_baseline(dict(ART)))
        other = sf.freeze_baseline({**ART, "spec/s.md": "x"})
        self.assertNotEqual(self.base["baselineDigest"], other["baselineDigest"])

    def test_apply_single_keeps_baseline(self):
        out = sf.apply_mutation(ART, self.base, mut(), PATCHES)
        self.assertIn("[6:0]", out["rtl/a.sv"])
        self.assertIn("[7:0]", ART["rtl/a.sv"])
        self.assertEqual(out["spec/s.md"], ART["spec/s.md"])

    def test_rejects_multiple_and_bad(self):
        with self.assertRaises(ValueError):
            sf.apply_mutation(ART, self.base, [mut(), mut(id="M2")], PATCHES)
        with self.assertRaises(ValueError):
            sf.apply_mutation(ART, self.base, mut(patchRef="dup"), PATCHES)
        with self.assertRaises(ValueError):
            sf.apply_mutation(ART, self.base, mut(patchRef="none"), PATCHES)
        with self.assertRaises(ValueError):
            sf.apply_mutation({**ART, "rtl/a.sv": "changed"}, self.base, mut(), PATCHES)

    def test_validate(self):
        self.assertEqual(sf.validate_mutation(mut(), self.base), [])
        self.assertIn("base_digest_mismatch", sf.validate_mutation(mut(baseDigest="sha256:0"), self.base))
        self.assertIn("missing:negativeControlRef", sf.validate_mutation(mut(negativeControlRef=""), self.base))
        self.assertIn("not_single_value:patchRef", sf.validate_mutation(mut(patchRef=["a", "b"]), self.base))
        self.assertIn("target_not_in_baseline", sf.validate_mutation(mut(targetArtifactRef="zz"), self.base))
        self.assertIn("unknown_category", sf.validate_mutation(mut(category="x"), self.base))

    def test_detection_and_false_positive(self):
        r = sf.evaluate_detection(mut(), [{"ref": "F-W", "kind": sf.STATIC, "location": "a.sv:1"}],
                                  [{"ref": "F-X", "kind": sf.RUNTIME, "location": "tb:3"}])
        self.assertEqual(r["status"], "detected")
        self.assertEqual(r["staticFindings"], ["F-W"])
        self.assertEqual(r["runtimeFailures"], [])
        self.assertFalse(r["negativeControlClean"])
        self.assertEqual(r["falsePositives"][0]["ref"], "F-X")

    def test_missed(self):
        r = sf.evaluate_detection(mut(), [{"ref": "F-OTHER", "kind": sf.RUNTIME}], [])
        self.assertEqual(r["status"], "missed")
        self.assertEqual(r["missingExpected"], ["F-W"])
        self.assertTrue(r["negativeControlClean"])

    def test_unknown_when_not_run_or_kind_undefined(self):
        self.assertEqual(sf.evaluate_detection(mut(), None, [])["status"], "unknown")
        self.assertEqual(sf.evaluate_detection(mut(), [{"ref": "F-W"}], [])["status"], "unknown")

    def test_category_coverage(self):
        c = sf.category_coverage([mut()])
        self.assertEqual(c["covered"], ["width_mismatch"])
        self.assertEqual(len(c["missing"]), 5)


if __name__ == "__main__":
    unittest.main()
