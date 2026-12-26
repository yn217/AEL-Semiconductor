"""Focused regressions for docs/56 and the independent IP oracle contract."""
import unittest

import verification_pattern_detail as v


class PatternDetailRegressions(unittest.TestCase):
    def test_long_schedule_and_cross_domain_zero_offset(self):
        steps = [{"id": str(i)} for i in range(1800)]
        schedule = [{"stepRef": str(i), "domainRef": "a" if i == 0 else "b",
                     "offset": 0, "repeat": 1,
                     "dependsOn": [str(i - 1)] if i else []} for i in range(1800)]
        self.assertEqual(v.check_schedule({"stimulus": steps}, schedule), [])
        schedule[0]["dependsOn"] = ["1799"]
        self.assertIn("dependency-cycle", {d["code"] for d in v.check_schedule({"stimulus": steps}, schedule)})

    def test_approved_na_from_other_snapshot_does_not_count(self):
        cp = dict(id="CP", required=True, result="na", freshness="none",
                  naApproved=True, snapshotId="old")
        verdict = v.pattern_verdict("p", "new", [cp])
        self.assertEqual(verdict["status"], "incomplete")
        self.assertIsNone(verdict["checkpoints"][0]["counted"])

    def test_mshr_requires_observed_action(self):
        oracle = v.MshrOracle()
        results, action = oracle.edge(1, cmd=(42, "a"))
        self.assertEqual(action, ("allocate", 0))
        self.assertEqual(results[0]["status"], "unknown")
        results, _ = oracle.edge(2, cmd=(42, "b"), observed_action="stall")
        self.assertEqual(results[0]["status"], "fail")

    def test_duplicate_results_and_unattributed_gold(self):
        with self.assertRaises(ValueError):
            v.aggregate_results([dict(checkpointId="CP", status="fail"),
                                 dict(checkpointId="CP", status="pass")], ["CP"])
        self.assertFalse(v.is_gold_approved({"goldApproval": {"reviewer": "reviewer"}}))
        self.assertFalse(v.is_gold_approved({"author": "a", "goldApproval": {"reviewer": " a "}}))
        self.assertTrue(v.is_gold_approved({"author": "a", "goldApproval": {"reviewer": "b"}}))


if __name__ == "__main__":
    unittest.main()
