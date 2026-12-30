"""Independent docs/96 §6/8.6 acceptance pairs on bounded fixtures."""
import tests  # checkout bootstrap
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import performance_scale as scale
import performance_summary as summary
import exploration_plan as exploration


def success(ms, mode="warm"):
    return dict(state="success", elapsedMs=ms, correctness=True, cacheMode=mode)


class PerformanceAcceptancePairs(unittest.TestCase):
    def test_scale_d01_d07_goals_require_complete_verified_trials(self):
        plan = summary.p0_measurement_plan(fixture_digest="fixture-1")
        self.assertEqual([(p["operationId"], p["goalMs"], p["repeatCount"])
                          for p in plan["operations"]],
                         [("initial_display", 1500, 30), ("select_counterpart", 150, 30),
                          ("open_10k_file", 500, 30)])
        self.assertIsNone(plan["separateOperations"][0]["goalMs"])
        for goal in (1500, 150, 500):
            self.assertEqual(summary.summarize_trials([success(goal)] * 30, required_count=30,
                                                      goal_ms=goal)["verdict"], "pass")
            self.assertEqual(summary.summarize_trials([success(goal + 1)] * 30, required_count=30,
                                                      goal_ms=goal)["verdict"], "fail")
            self.assertEqual(summary.summarize_trials([], required_count=30,
                                                      goal_ms=goal)["verdict"], "not_measured")

    def test_scale_d02_d03_cold_warm_and_rank_are_independent(self):
        trials = [success(i, "cold") for i in range(30, 0, -1)]
        trials += [success(100, "warm")] * 30
        grouped = summary.summarize_by_cache_mode(trials, required_count=30)
        self.assertEqual((grouped["cold"]["p95Ms"], grouped["cold"]["maxMs"]), (29, 30))
        self.assertEqual(grouped["warm"]["p95Ms"], 100)
        with self.assertRaises(ValueError):
            summary.summarize_by_cache_mode([success(1, "mixed")], required_count=30)

    def test_scale_d04_sys96_03_failure_and_unknown_never_pass(self):
        for failure in (dict(state="timeout"), dict(state="failed"), dict(state="interrupted"),
                        dict(state="success", elapsedMs=1, correctness=False)):
            result = summary.summarize_trials([success(1)] * 29 + [failure],
                                              required_count=30, goal_ms=150)
            self.assertEqual(result["verdict"], "incomplete")
            self.assertEqual(result["counts"]["success"], 29)
        state = scale.apply_limit("original", "partial", True)
        self.assertEqual((state["active"], state["partial"], state["diagnostic"]),
                         ("original", True, "limit_reached"))
        self.assertEqual(scale.apply_limit("original", "complete", False)["active"], "complete")

    def test_scale_d05_sys96_01_million_space_is_requested_by_page(self):
        plan = dict(id="P1", revision=1)
        cursor = exploration.new_cursor("P1", 1)
        produced = []
        def produce(ordinal):
            produced.append(ordinal)
            return ordinal
        items, cursor = exploration.page(plan, cursor, 1_000_000, produce, size=25)
        self.assertEqual(items, [dict(ordinal=str(i), value=i) for i in range(25)])
        self.assertEqual(produced, list(range(25)))
        self.assertFalse(cursor["exhausted"])
        with self.assertRaises(ValueError):
            exploration.page(plan, cursor, 1_000_000, produce, size=1_000_000)

    def test_sys96_02_snapshot_profile_and_mode_must_match(self):
        record = dict(snapshotId="S1", profileId="P1", cacheMode="warm")
        self.assertTrue(scale.check_measurement_set([record, dict(record)])["ok"])
        for change in (dict(snapshotId="S2"), dict(profileId="P2"), dict(cacheMode="cold"),
                       dict(profileId="")):
            self.assertFalse(scale.check_measurement_set([record, dict(record, **change)])["ok"])

    def test_scale_d06_index_content_not_insertion_order(self):
        full = {"a": [1, 2], "b": [3]}
        self.assertTrue(scale.incremental_index_check({"b": [3], "a": [1, 2]}, full)["performanceEvaluable"])
        self.assertFalse(scale.incremental_index_check({"a": [1], "b": [3]}, full)["performanceEvaluable"])

    def test_sys96_04_report_preserves_raw_trials_and_no_goal(self):
        trials = [success(5)] * 29 + [dict(state="timeout", cacheMode="warm")]
        record = scale.build_measurement("open", "warm", trials, warmup_count=0,
                                         cache_clear_method="not cleared", goal_ms=500)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            scale.save_measurement_report(path, [record], fixture_digest="fixture-1")
            saved = json.loads(path.read_text(encoding="utf8"))
        self.assertEqual(saved["fixtureDigest"], "fixture-1")
        self.assertEqual(saved["records"][0]["rawTrials"], trials)
        self.assertEqual(saved["records"][0]["summary"]["verdict"], "incomplete")
        self.assertEqual(saved["records"][0]["failedCount"], 1)


if __name__ == "__main__":
    unittest.main()
