import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.ai.ai_context_dependency_trace import pin_candidate_context, evaluate_candidate_context


def unit(scope, raw):
    return {"unitId": "same-name", "scopeKey": scope, "artifactId": "spec",
            "rawDigest": raw, "representation": "raw", "span": [0, 5],
            "rawContent": "private source"}


class ContextDependencyTraceTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b = unit("instance-A", "a1"), unit("instance-B", "b1")
        self.logs = {"run-A:0-5": "l1", "run-B:0-5": "l2"}
        self.searches = {"scope-A": "empty-v1", "scope-B": "v1"}
        self.records = [
            pin_candidate_context(name, {"snapshotId": "S1", "profileId": "P", "providedUnits": [u]},
                                  log_refs=[log], logs=self.logs,
                                  search_refs=[search], searches=self.searches)
            for name, u, log, search in (
                ("A", self.a, "run-A:0-5", "scope-A"),
                ("B", self.b, "run-B:0-5", "scope-B"))]

    def states(self, units=None, logs=None, searches=None):
        return [evaluate_candidate_context(r, units if units is not None else [self.a, self.b],
                    logs=logs if logs is not None else self.logs,
                    searches=searches if searches is not None else self.searches,
                    snapshot_id="S2", profile_id="P")["state"]
                for r in self.records]

    def test_control_and_unrelated_change(self):
        self.assertEqual(self.states(), ["current", "current"])
        self.assertEqual(self.states(units=[self.a, dict(self.b, rawDigest="b2")]),
                         ["current", "stale"])
        self.assertNotIn("private source", str(self.records))
        self.assertNotIn("run-B", str(self.records[0]))

    def test_log_and_zero_hit_search_changes_are_scoped(self):
        self.assertEqual(self.states(logs=dict(self.logs, **{"run-A:0-5": "l3"})),
                         ["stale", "current"])
        self.assertEqual(self.states(searches=dict(self.searches, **{"scope-A": "new-document"})),
                         ["stale", "current"])

    def test_missing_version_and_required_context_are_unknown(self):
        self.assertEqual(self.states(logs=dict(self.logs, **{"run-A:0-5": None})),
                         ["unknown", "current"])
        record = pin_candidate_context("C", {"snapshotId": "S1", "profileId": "P", "providedUnits": [],
                    "omittedUnits": [{"unitId": "missing", "required": True}]})
        self.assertEqual(evaluate_candidate_context(record, [], snapshot_id="S1", profile_id="P")["state"], "unknown")

    def test_profile_and_snapshot_are_reported_without_global_invalidation(self):
        result = evaluate_candidate_context(self.records[0], [self.a], logs=self.logs,
                                            searches=self.searches, snapshot_id="S2", profile_id="Q")
        self.assertEqual(result["state"], "stale")
        self.assertEqual((result["originalSnapshotId"], result["evaluatedSnapshotId"]), ("S1", "S2"))
        self.assertFalse(result["approved"])

    def test_moved_unit_and_duplicate_scope(self):
        self.assertEqual(self.states(units=[dict(self.a, artifactId="other"), self.b]),
                         ["stale", "current"])
        with self.assertRaises(ValueError):
            self.states(units=[self.a, self.a])


if __name__ == "__main__":
    unittest.main()
