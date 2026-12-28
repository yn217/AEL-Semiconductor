"""Target-backed docs/83 §7.2 gates and scope isolation."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.analysis.spec_completeness_targets import evaluate_targets, reevaluate_targets, scope_digest

SCOPE = dict(id="S1", snapshotId="SNAP1", profileId="P1", catalogDigest="C1", partitionDigest="P1",
             ruleSetDigest="R1", bounds=dict(dimensions=["source"]), approvalState="approved")
HUMAN = dict(state="approved", reviewerKind="human", reviewerId="REV", evidenceRef="REVIEW-1")


def target(key, scope=SCOPE, **changes):
    return dict(targetKey=key, scopeDigest=scope_digest(scope), state="evaluated",
                applicability="applicable", evidenceRef="SRC-1", review=HUMAN) | changes


def exclusion(key, decision=HUMAN, scope=SCOPE):
    return dict(targetKey=key, scopeDigest=scope_digest(scope), decision=decision)


def run(data, scope=SCOPE, **changes):
    gate = dict(cursor_exhausted=True, missing_materials=0) | changes
    return evaluate_targets(scope, dict(source=data), **gate)


class TargetCompletenessTests(unittest.TestCase):
    def test_d01_d02_unique_targets_and_only_human_approved_exclusions(self):
        keys = ["T%d" % n for n in range(100)]
        records = [target(k, state="evaluated" if n < 70 else "queued") for n, k in enumerate(keys)]
        data = dict(plannedKeys=keys + keys[:2], targets=records + records[:2],
                    exclusions=[exclusion(k) for k in keys[:10]])
        result = run(data)
        rates = result["dimensions"]["source"]
        self.assertEqual((rates["enumeration"]["numerator"], rates["enumeration"]["denominator"]), ("100", "100"))
        self.assertEqual((rates["evaluation"]["numerator"], rates["evaluation"]["denominator"]), ("60", "90"))
        self.assertEqual(rates["review"]["rate"], 60 / 90)
        self.assertFalse(result["complete"])
        data["exclusions"] = [exclusion(k, dict(HUMAN, reviewerKind="ai")) for k in keys[:10]]
        rates = run(data)["dimensions"]["source"]
        self.assertEqual((rates["evaluation"]["numerator"], rates["evaluation"]["denominator"]), ("70", "100"))

    def test_d03_unknown_and_zero_have_no_rate(self):
        for plan in (None, []):
            result = run(dict(plannedKeys=plan, targets=[]))
            for metric in ("enumeration", "evaluation", "review"):
                self.assertIsNone(result["dimensions"]["source"][metric]["rate"])
                self.assertTrue(result["dimensions"]["source"][metric]["reason"])
            self.assertFalse(result["complete"])

    def test_d04_d05_missing_source_undecided_and_failed_are_not_evaluated(self):
        keys = ["A", "B", "C", "D"]
        records = [target("A", evidenceRef=None), target("B", state="blocked"),
                   target("C", state="failed"), target("D", applicability="undecided")]
        result = run(dict(plannedKeys=keys, targets=records), missing_materials=1, cursor_exhausted=False)
        self.assertEqual(result["dimensions"]["source"]["evaluation"]["numerator"], "0")
        self.assertEqual(result["ledger"]["source"]["undecided"], ["D"])
        self.assertFalse(result["complete"])
        self.assertTrue(any("missingMaterials" in b for b in result["blockers"]))
        self.assertTrue(any("cursorExhausted" in b for b in result["blockers"]))

    def test_complete_requires_human_review_and_scope_fixed(self):
        data = dict(plannedKeys=["A"], targets=[target("A")])
        result = run(data)
        self.assertTrue(result["complete"])
        self.assertIn("unknown requirements", result["note"])
        data["targets"][0] = target("A", review=dict(HUMAN, reviewerKind="ai"))
        self.assertFalse(run(data)["complete"])
        data["targets"][0] = target("A", review=None)
        self.assertFalse(run(data)["complete"])
        data["targets"][0] = target("A")
        self.assertFalse(run(data, scope=dict(SCOPE, approvalState="draft"))["complete"])

    def test_d06_scope_change_retains_old_denominator_and_rejects_stale_records(self):
        first = run(dict(plannedKeys=["A"], targets=[target("A")]))
        changed = dict(SCOPE, snapshotId="SNAP2", profileId="P2")
        data = dict(plannedKeys=["A", "B"], targets=[target("A", changed)])
        history = reevaluate_targets([first], changed, dict(source=data),
                                     cursor_exhausted=False, missing_materials=0)
        self.assertEqual([h["superseded"] for h in history], [True, False])
        self.assertEqual([h["dimensions"]["source"]["evaluation"]["denominator"] for h in history], ["1", "2"])
        with self.assertRaises(ValueError):
            run(dict(plannedKeys=["A"], targets=[target("A")]), scope=changed)
        with self.assertRaises(ValueError):
            reevaluate_targets(history, changed, dict(source=data), cursor_exhausted=True, missing_materials=0)

    def test_missing_dimension_and_conflicting_or_out_of_scope_keys(self):
        scope = dict(SCOPE, bounds=dict(dimensions=["source", "interaction"]))
        data = dict(plannedKeys=["A"], targets=[target("A", scope)])
        result = run(data, scope=scope)
        self.assertFalse(result["complete"])
        self.assertIsNone(result["dimensions"]["interaction"]["evaluation"]["rate"])
        for records in ([target("A"), target("A", state="failed")], [target("B")]):
            with self.assertRaises(ValueError):
                run(dict(plannedKeys=["A"], targets=records))


if __name__ == "__main__":
    unittest.main()
