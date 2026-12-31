from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from coverage_metrics import (combination_obligations, compare_versions, filtered_view, formal_summary,
                              metric_snapshot, rollup, valid_result_ids, verify_snapshot)

D = dict(family="COV-004", metricId="COV-004-PROCESSED", scopeId="S1", policyRevision="P1",
         expectedSetRef="SET-1", aggregationRevision="AGG-1")


def ids(n, p="I"):
    return ["%s%d" % (p, i) for i in range(n)]


class T(unittest.TestCase):
    def test_approval_without_valid_result_is_reported(self):
        snap = metric_snapshot(D, ['a'], [], approved=['a', 'outside'])
        self.assertEqual(snap['unprocessedApprovedIds'], ['a'])
        self.assertEqual(snap['unexpectedApprovedIds'], ['outside'])
        self.assertFalse(snap['complete'])

    def test_completion_residual_uses_union_of_approval_and_exclusion(self):
        exclusion = dict(id="b", reason="out_of_scope", sourceRef="S", rule="R", revision="1", approver="reviewer")
        snap = metric_snapshot(D, ["a", "b", "c"], ["a", "b"], approved=["a", "b"], exclusions=[exclusion])
        self.assertEqual(snap["remaining"], 1)
        self.assertEqual(snap["completionRemaining"], 1)
        snap = metric_snapshot(D, ["a", "b", "c"], ["a"], approved=["a"], exclusions=[exclusion])
        self.assertEqual((snap["remaining"], snap["completionRemaining"]), (2, 1))

    def test_rollup_does_not_credit_another_groups_unexpected_result(self):
        groups = {
            "one": dict(scope="S", policyRevision="P", expected=["a"], valid=["b"], approved=["a"]),
            "two": dict(scope="S", policyRevision="P", expected=["b"], valid=[], approved=[]),
        }
        result = rollup(groups, D)
        self.assertEqual(result["numerator"], 0)
        self.assertEqual(result["approved"], 1)
        self.assertEqual(result["unexpectedGroupResults"], ["b"])
        self.assertFalse(metric_snapshot(D, ["a"], ["a", "x"])["complete"])
        self.assertFalse(metric_snapshot(D, ["a"], ["a", "a"])["complete"])

    def test_blocker_iterators_preserve_completion(self):
        complete = metric_snapshot(D, ["a"], ["a"], upstream_blockers=iter(()))
        blocked = metric_snapshot(D, ["a"], ["a"], upstream_blockers=iter(["review"]))
        self.assertTrue(complete["complete"])
        self.assertFalse(blocked["complete"])
        self.assertEqual(blocked["upstreamBlockers"], ["review"])

    def test_pages_96(self):
        s = metric_snapshot(dict(D, family="COV-002"), ids(500), ids(480))
        self.assertEqual(s["ratio"], 0.96)
        self.assertEqual(s["display"], "96.00%")

    def test_provisional_reference_only(self):
        s = metric_snapshot(D, ids(8420), ids(7000), denominator_state="PROVISIONAL",
                            upstream_blockers=["UNPARSED-PAGES"])
        self.assertEqual(s["display"], "83.14%")
        self.assertTrue(s["referenceOnly"])
        self.assertFalse(s["complete"])

    def test_unknown_and_zero_denominator_null(self):
        u = metric_snapshot(D, [], [], denominator_state="UNKNOWN")
        self.assertIsNone(u["ratio"])
        self.assertIsNone(u["denominator"])
        with self.assertRaises(ValueError):
            metric_snapshot(D, [], [])
        z = metric_snapshot(D, [], [], empty_justification="approved empty")
        self.assertIsNone(z["ratio"])

    def test_duplicates_unexpected_partial_stale(self):
        results = [dict(id="a", processState="COMPLETE", revision=2),
                   dict(id="a", processState="COMPLETE", revision=2),
                   dict(id="b", processState="PARTIAL", revision=2),
                   dict(id="c", processState="COMPLETE", revision=1),
                   dict(id="x", processState="COMPLETE", revision=2)]
        s = metric_snapshot(D, ["a", "b", "c"], valid_result_ids(results, 2))
        self.assertEqual(s["numerator"], 1)
        self.assertEqual(s["duplicateResults"], ["a"])
        self.assertEqual(s["unexpectedIds"], ["x"])
        self.assertEqual(s["unprocessedIds"], ["b", "c"])

    def test_no_round_up_to_100(self):
        self.assertEqual(metric_snapshot(D, ids(100000), ids(99999))["display"], "99.99%")

    def test_processed_vs_approved_separate(self):
        s = metric_snapshot(D, ids(10000), ids(8000), approved=ids(6000))
        self.assertEqual((s["ratio"], s["approvedRatio"], s["approvedOfProcessedRatio"]), (0.8, 0.6, 0.75))

    def test_exclusions(self):
        x = dict(id="I0", reason="not_applicable", sourceRef="src", rule="R", revision="1", approver="a")
        s = metric_snapshot(D, ids(4), ids(4)[1:3], exclusions=[x])
        self.assertEqual((s["excludedApproved"], s["originalDenominator"], s["denominator"]), (1, 4, 4))
        self.assertEqual(s["applicableRatio"], 2 / 3)
        for reason in ("timeout", "unparsed", "budget"):
            with self.assertRaises(ValueError):
                metric_snapshot(D, ids(4), [], exclusions=[dict(x, reason=reason)])

    def test_rollup_union_and_compat(self):
        g = {"ch1": dict(scope="S1", policyRevision="P1", expected=["a", "b"], valid=["a"]),
             "ch2": dict(scope="S1", policyRevision="P1", expected=["b", "c"], valid=["a", "b"],
                         state="PROVISIONAL")}
        r = rollup(g, D)
        self.assertEqual((r["numerator"], r["denominator"]), (2, 3))
        self.assertEqual(r["denominatorState"], "PROVISIONAL")
        g["ch2"]["policyRevision"] = "P2"
        with self.assertRaises(ValueError):
            rollup(g, D)

    def test_filter_keeps_overall(self):
        s = metric_snapshot(D, ids(10), ids(5))
        f = filtered_view(s, ids(2), ids(5))
        self.assertEqual(f["overall"]["denominator"], 10)
        self.assertEqual(f["filtered"]["denominator"], 2)

    def test_incremental_matches_full(self):
        E, V = ids(50), ids(20)
        s = metric_snapshot(D, E, V)
        self.assertEqual(verify_snapshot(s, E, V), [])
        self.assertIn("ratio", verify_snapshot(dict(s, ratio=1.0), E, V))
        self.assertIn("numerator", verify_snapshot(dict(s, numerator=21), E, V))
        self.assertIn("complete", verify_snapshot(dict(s, complete=True), E, V))
        self.assertIn("approved", verify_snapshot(dict(s, approved=999), E, V))

    def test_version_compare(self):
        c = compare_versions(dict(expected=["a"]), dict(expected=["a", "b"]))
        self.assertEqual((c["added"], c["denominatorDelta"]), (["b"], 1))

    def test_formal_and_combination(self):
        out = {}
        for p, n, v in (("s", 300, "SAT"), ("u", 500, "UNSAT"), ("k", 60, "UNKNOWN"),
                        ("t", 40, "TIMEOUT"), ("n", 100, "NOT_RUN")):
            out.update(dict.fromkeys(ids(n, p), v))
        f = formal_summary(out)
        self.assertEqual((f["executedRatio"], f["decidedRatio"]), (0.9, 0.8))
        obl = combination_obligations(ids(16, "c"), ["o1", "o2", "o3"])
        s = metric_snapshot(dict(D, family="COV-015"), obl, obl[:12])
        self.assertEqual(s["denominator"], 48)
        s4 = metric_snapshot(dict(D, family="COV-015"), ids(16, "c"), ids(12, "c"))
        self.assertEqual(s4["ratio"], 0.75)

    def test_bad_family(self):
        with self.assertRaises(ValueError):
            metric_snapshot(dict(D, family="COV-099"), ["a"], [])


if __name__ == "__main__":
    unittest.main()
