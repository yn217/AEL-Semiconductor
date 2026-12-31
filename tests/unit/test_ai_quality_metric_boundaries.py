import math
import unittest

from sael.ai.ai_quality_regression import compare_runs, score


class QualityMetricBoundaryTests(unittest.TestCase):
    def test_failed_and_unprocessed_outputs_do_not_inflate_recall(self):
        gold = [dict(id="C", required=[dict(id="A", role="r")])]
        for status in ("failed", "unprocessed"):
            result = [dict(caseId="C", status=status, candidates=[dict(anchor="A", role="r")])]
            metrics = score(gold, result)["metrics"]
            self.assertEqual(metrics["roleRecall"]["value"], 0)
            self.assertEqual(metrics["unprocessedCases"], 1)

    def test_alternative_matching_does_not_double_count(self):
        gold = [dict(id="C", required=[dict(id="A", role="r", alternatives=["B"]),
                                       dict(id="B", role="r")])]
        result = [dict(caseId="C", status="ok", candidates=[dict(anchor="B", role="r"),
                    dict(anchor="B", role="r")], canonicalChanged=False)]
        metrics = score(gold, result, {"A", "B"})["metrics"]
        self.assertEqual(metrics["roleRecall"]["value"], 0.5)
        self.assertEqual(metrics["duplicates"], 1)
        result[0]["candidates"].append(dict(anchor="A", role="r"))
        self.assertEqual(score(gold, result)["metrics"]["roleRecall"]["value"], 1)

    def test_nonfinite_cost_and_time_are_unknown(self):
        gold = [dict(id="C", required=[])]
        result = [dict(caseId="C", status="ok", candidates=[], seconds=math.nan, cost=math.inf)]
        metrics = score(gold, result)["metrics"]
        self.assertEqual(metrics["seconds"]["status"], "unknown")
        self.assertEqual(metrics["cost"]["status"], "unknown")
        self.assertEqual(metrics["precision"]["status"], "N/A")

    def test_unmeasured_cases_are_not_reported_as_improvements(self):
        before = dict(goldDigest="G", snapshotId="S", profileId="P",
                      cases={"A": {"passed": None, "falsePositives": []}})
        after = dict(before, cases={"A": {"passed": True, "falsePositives": ["x"]}})
        report = compare_runs(before, after)
        self.assertEqual(report["improvements"], [])
        self.assertEqual(report["undecided"], ["A"])
        self.assertEqual(report["newFalsePositives"], {"A": ["x"]})
        self.assertEqual(compare_runs(before, dict(after, snapshotId="S2"))["status"], "incomparable")

    def test_missing_alarm_measurement_is_not_an_empty_measurement(self):
        before = dict(goldDigest='G', cases={'A': dict(passed=True)})
        after = dict(before, cases={'A': dict(passed=True, falsePositives=['X'])})
        report = compare_runs(before, after)
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['newFalsePositives'], {})
        self.assertEqual(report['unmeasuredFalsePositives'], ['A'])
