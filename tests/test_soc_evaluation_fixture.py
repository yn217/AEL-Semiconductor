import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import soc_evaluation_fixture as fx
import soc_evaluation_fixture as sf

M = dict(fixtureId="soc_eval", version="0.1", stage="M5", profileRefs=["p1"], artifactDigests={}, oracleRefs=["O1"],
         mutationRefs=[], executionStatus="not_run")
O = dict(id="O1", targetRefs=["t"], initialState={}, stimuli=["s"], expectedObservations=["e"], allowedOutcomes=["pass"],
         sourceAnchors=["a"], reviewRefs=["r"])


def codes(findings):
    return [f["code"] for f in findings]


class Fixture(unittest.TestCase):
    def test_manifest_ok_and_missing(self):
        self.assertEqual(fx.check_manifest(M, dict(functional=[O])), [])
        bad = {k: v for k, v in M.items() if k != "stage"}
        self.assertIn("MISSING_FIELD", codes(fx.check_manifest(bad)))
        self.assertEqual(codes(fx.check_manifest(None)), ["BAD_MANIFEST"])

    def test_status_never_success(self):
        for s in fx.EXECUTION_STATUS:
            self.assertEqual(fx.execution_status(s), s)
        self.assertEqual(fx.execution_status("pass"), "unknown")
        self.assertIn("UNKNOWN_EXECUTION_STATUS", codes(fx.check_manifest(dict(M, executionStatus="pass"))))

    def test_oracle_kinds_separate(self):
        self.assertIn("ORACLE_KIND_MIXED", codes(fx.check_manifest(M, dict(functional=[O], trace_span=[O]))))
        self.assertIn("UNRESOLVED_ORACLE_REF", codes(fx.check_manifest(M, dict(functional=[]))))
        self.assertIn("UNKNOWN_ORACLE_KIND", codes(fx.check_manifest(M, dict(other=[]))))

    def test_oracle_readiness(self):
        self.assertEqual(fx.check_oracle(O)["readiness"], "ready")
        self.assertEqual(fx.check_oracle(dict(O, reviewRefs=[]))["readiness"], "unreviewed")
        r = fx.check_oracle(dict(O, sourceAnchors=[]))
        self.assertEqual((r["readiness"], codes(r["findings"])), ("unknown", ["EMPTY_FIELD"]))
        self.assertEqual(fx.check_oracle(None)["readiness"], "unknown")

    def test_profile_mix_rejected(self):
        self.assertEqual(fx.check_compatible(M, dict(M, profileRefs=["p2"]))["status"], "rejected")
        self.assertEqual(fx.check_compatible(M, M)["status"], "compatible")
        self.assertEqual(fx.check_compatible(dict(M, profileRefs=[]), M)["status"], "unknown")

    def test_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "specs").mkdir()
            r = fx.inventory(d)
            self.assertEqual(r["status"], "incomplete")
            self.assertNotIn("specs", r["missing"])
            self.assertIn("verif/uvm", r["missing"])
            self.assertFalse((Path(d) / "rtl").exists())

    def test_models(self):
        q = fx.AbstractQueue(1)
        self.assertEqual((q.push(1), q.push(2), q.pop(), q.pop()), ("ok", "overflow", ("ok", 1), ("underflow", None)))
        t = fx.TransactionTable()
        t.request(1, "a")
        t.request(1, "b")
        self.assertEqual((t.respond(1, "b"), t.respond(1, "a"), t.respond(2, "x")),
                         ("order_violation", "ok", "unexpected_response"))
        c = fx.CreditLedger(1)
        self.assertEqual((c.consume(), c.consume(), c.release(2), c.leaked()), ("ok", "no_credit", "over_release", 1))
        m = fx.MshrWaiterTable(1)
        self.assertEqual((m.miss(1, "a"), m.miss(1, "b"), m.miss(2, "c")), ("allocated", "merged", "full"))
        self.assertEqual(m.fill(1), ["a", "b"])
        with self.assertRaises(ValueError):
            fx.AbstractQueue(0)

    def test_independent_of_rtl(self):
        src = Path(fx.__file__).read_text(encoding="utf-8")
        self.assertNotIn("sv_adapter", src)
        self.assertNotIn("import examples", src)


ART = {"rtl/a.sv": "logic [7:0] d;\nlogic [7:0] e;\n", "spec/s.md": "reset order\n"}
PATCHES = {"p1": {"find": "[7:0] d", "replace": "[6:0] d"}, "dup": {"find": "[7:0]", "replace": "x"}}


def mut(**kw):
    base = sf.freeze_baseline(ART)
    m = {"id": "M1", "baseDigest": base["artifactDigests"]["rtl/a.sv"], "targetArtifactRef": "rtl/a.sv",
         "patchRef": "p1", "expectedFindingRefs": ["F-W"], "negativeControlRef": "ctl",
         "category": "width_mismatch"}
    m.update(kw)
    return m


class Mutation(unittest.TestCase):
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


ROOT = Path(__file__).resolve().parents[1]


class SocEvaluationFixtureTest(unittest.TestCase):
    def test_scenarios(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        proc = subprocess.run(
            [node, str(ROOT / "tests" / "soc_evaluation_fixture.mjs")],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
