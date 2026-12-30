"""docs/99 §8.3: independently isolated fault injections and controls."""
import tests  # checkout bootstrap
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import soc_evaluation_fixture as fixture


class MutationContract(unittest.TestCase):
    def setUp(self):
        self.root = ROOT / "examples/soc_eval"
        self.artifacts = fixture.load_artifacts(self.root)
        self.base = fixture.freeze_baseline(self.artifacts)
        self.mutations, self.patches = fixture.load_mutations(self.root)

    def test_each_fault_changes_one_artifact_and_has_clean_control(self):
        expected = {
            "MUT-WIDTH": ("conn.width_mismatch", "static_spec"),
            "MUT-RESET-ORDER": ("dom.reset_order_missing", "static_spec"),
            "MUT-CREDIT-LEAK": ("credit.credit_leak", "runtime_fail"),
            "MUT-ORDER-VIOLATION": ("order.ordering_violation", "runtime_fail"),
            "MUT-SPEC-GAP": ("spec.expectation_missing", "static_spec"),
            "MUT-STALE-EVIDENCE": ("evid.stale", "static_spec"),
        }
        self.assertEqual({m["id"] for m in self.mutations}, set(expected))
        self.assertEqual(fixture.detect_findings(self.artifacts), [])
        for mutation in self.mutations:
            with self.subTest(mutation=mutation["id"]):
                changed = fixture.apply_mutation(self.artifacts, self.base, mutation, self.patches)
                self.assertEqual([k for k in changed if changed[k] != self.artifacts[k]],
                                 [mutation["targetArtifactRef"]])
                findings = fixture.detect_findings(changed)
                ref, kind = expected[mutation["id"]]
                self.assertIn((ref, kind), [(f["ref"], f["kind"]) for f in findings])
                self.assertTrue(fixture.run_fixture_mutation(
                    self.artifacts, self.base, mutation, self.patches)["qualified"])
        self.assertEqual(fixture.freeze_baseline(self.artifacts), self.base)

    def test_changed_non_target_and_unknown_control_are_rejected(self):
        mutation = self.mutations[0]
        other = next(k for k in self.artifacts if k != mutation["targetArtifactRef"])
        changed = dict(self.artifacts, **{other: self.artifacts[other] + "\n"})
        with self.assertRaisesRegex(ValueError, "baseline_artifacts_changed"):
            fixture.apply_mutation(changed, self.base, mutation, self.patches)
        with self.assertRaisesRegex(ValueError, "negative_control_unresolved"):
            fixture.run_fixture_mutation(self.artifacts, self.base,
                                         dict(mutation, negativeControlRef="missing"), self.patches)

    def test_no_op_patch_and_malformed_findings_do_not_qualify(self):
        mutation = self.mutations[0]
        patch = self.patches[mutation["patchRef"]]
        patches = dict(self.patches, **{mutation["patchRef"]: dict(patch, replace=patch["find"])})
        with self.assertRaisesRegex(ValueError, "patch_has_no_effect"):
            fixture.apply_mutation(self.artifacts, self.base, mutation, patches)
        result = fixture.evaluate_detection(mutation, [None], [])
        self.assertEqual(result["status"], "unknown")
        result = fixture.evaluate_detection(mutation, [dict(ref="conn.width_mismatch", kind="static_spec")],
                                            [dict(ref="noise", kind="runtime_fail")])
        self.assertFalse(result["qualified"])
        self.assertEqual(result["falsePositives"][0]["ref"], "noise")


if __name__ == "__main__":
    unittest.main()
