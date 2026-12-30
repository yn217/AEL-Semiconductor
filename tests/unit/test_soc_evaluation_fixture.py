import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import soc_evaluation_fixture as fx
import soc_evaluation_fixture as sf

M = dict(fixtureId="soc_eval", version="0.1", stage="M5", snapshotId="S1", profileRefs=["p1"], artifactDigests={}, oracleRefs=["O1"],
         mutationRefs=[], executionStatus="not_run")
O = dict(id="O1", targetRefs=["t"], initialState={}, stimuli=[{"op": "push", "value": 1}], expectedObservations=["e"], allowedOutcomes=["pass"],
         sourceAnchors=[dict(file="f", anchor="a")], reviewRefs=["r"])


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
        self.assertIn("DUPLICATE_ORACLE_ID", codes(fx.check_manifest(M, dict(functional=[O], trace_span=[O, O]))))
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
        self.assertEqual(fx.check_compatible({k: v for k, v in M.items() if k != 'snapshotId'}, M)["code"], "NO_SNAPSHOT")
        unpinned = {k: v for k, v in M.items() if k != 'snapshotId'}
        self.assertEqual(fx.check_compatible(unpinned, unpinned)["status"], "unknown")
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


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "examples" / "soc_eval"
EXPECTED_KIND = {"MUT-WIDTH": sf.STATIC, "MUT-RESET-ORDER": sf.STATIC, "MUT-CREDIT-LEAK": sf.RUNTIME,
                 "MUT-ORDER-VIOLATION": sf.RUNTIME, "MUT-SPEC-GAP": sf.STATIC, "MUT-STALE-EVIDENCE": sf.STATIC}


class RealFixtureMutation(unittest.TestCase):
    def setUp(self):
        self.arts = sf.load_artifacts(FIXTURE)
        self.base = sf.freeze_baseline(self.arts)
        self.muts, self.patches = sf.load_mutations(FIXTURE)

    def test_all_six_categories_defined_and_ids_match_manifest(self):
        self.assertEqual(sf.category_coverage(self.muts)["missing"], [])
        self.assertEqual(len(self.muts), 6)
        import json
        m = json.loads((FIXTURE / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([x["id"] for x in self.muts], [x["id"] for x in m["mutationRefs"]])

    def test_baseline_is_pinned_and_control_is_clean(self):
        self.assertEqual(self.base, sf.freeze_baseline(sf.load_artifacts(FIXTURE)))
        for m in self.muts:
            self.assertEqual(sf.validate_mutation(m, self.base), [], m["id"])
        self.assertEqual(sf.detect_findings(self.arts), [])

    def test_each_mutation_alone_is_detected_with_single_cause(self):
        for m in self.muts:
            with self.subTest(m["id"]):
                r = sf.run_fixture_mutation(self.arts, self.base, m, self.patches)
                self.assertEqual(r["status"], "detected")
                self.assertEqual(r["missingExpected"], [])
                self.assertTrue(r["negativeControlClean"])
                self.assertEqual(r["falsePositives"], [])
                found = {f["ref"] for f in r["detections"]}
                self.assertEqual(found, set(m["expectedFindingRefs"]))
                self.assertEqual(set(r["staticFindings"]) | set(r["runtimeFailures"]), found)
                self.assertTrue(all(d["location"] for d in r["detections"]))
                self.assertEqual({d["kind"] for d in r["detections"]}, {EXPECTED_KIND[m["id"]]})

    def test_static_and_runtime_are_separate(self):
        by = {m["id"]: sf.run_fixture_mutation(self.arts, self.base, m, self.patches) for m in self.muts}
        self.assertEqual(by["MUT-SPEC-GAP"]["runtimeFailures"], [])
        self.assertEqual(by["MUT-CREDIT-LEAK"]["staticFindings"], [])
        self.assertEqual(by["MUT-ORDER-VIOLATION"]["staticFindings"], [])
        self.assertEqual(by["MUT-WIDTH"]["runtimeFailures"], [])

    def test_sources_untouched_and_no_stacking(self):
        before = dict(self.arts)
        m1, m2 = self.muts[0], self.muts[2]
        mutated = sf.apply_mutation(self.arts, self.base, m1, self.patches)
        self.assertEqual(self.arts, before)
        self.assertNotEqual(mutated, before)
        with self.assertRaises(ValueError):
            sf.apply_mutation(self.arts, self.base, [m1, m2], self.patches)
        stale = dict(self.arts, **{m1["targetArtifactRef"]: mutated[m1["targetArtifactRef"]]})
        with self.assertRaisesRegex(ValueError, "artifact_differs_from_baseline"):
            sf.apply_mutation(stale, self.base, m1, self.patches)

    def test_undefined_inputs_are_unknown_not_clean(self):
        partial = {k: v for k, v in self.arts.items() if k != "mutations/baseline/order-events.json"}
        self.assertIsNone(sf.detect_findings(partial))
        self.assertEqual(sf.evaluate_detection(self.muts[0], None, [])["status"], "unknown")
        broken = dict(self.arts, **{"mutations/baseline/contract.json": "{"})
        self.assertIsNone(sf.detect_findings(broken))

    def test_profile_and_version_difference_is_a_control_false_positive(self):
        import json
        c = json.loads(self.arts["mutations/baseline/contract.json"])
        c["profileRef"] = "P2"
        other = dict(self.arts, **{"mutations/baseline/contract.json": json.dumps(c)})
        refs = {f["ref"] for f in sf.detect_findings(other)}
        self.assertIn("ip.profile_mismatch", refs)
        c = json.loads(self.arts["mutations/baseline/contract.json"])
        c["ipBindings"][0]["versionDigest"] = ""
        other = dict(self.arts, **{"mutations/baseline/contract.json": json.dumps(c)})
        self.assertIn("ip.version_unknown", {f["ref"] for f in sf.detect_findings(other)})
        r = sf.evaluate_detection(self.muts[0], sf.detect_findings(self.arts), sf.detect_findings(other))
        self.assertFalse(r["negativeControlClean"])
        self.assertTrue(r["falsePositives"])

    def test_missing_expected_is_missed(self):
        m = dict(self.muts[0], expectedFindingRefs=["conn.no_such_rule"])
        r = sf.run_fixture_mutation(self.arts, self.base, m, self.patches)
        self.assertEqual((r["status"], r["missingExpected"]), ("missed", ["conn.no_such_rule"]))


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
