"""Finite reference cases for docs/88 v0.33. No RTL execution is claimed."""
import tests  # checkout bootstrap
import unittest

from sael.verification import pattern_reduction as reduction
from sael.verification import pattern_reduction_run as run


def pattern(pid, cost, covers):
    return dict(id=pid, cost=cost, costUnit="seconds", profileId="P",
                signatureVersion="v1", resetAssumption="reset", transactionId="tx",
                resourceCoordinate="fifo", terminationCondition="done",
                covers=[dict(key=k, basis="exact", sourceRefs=["A"]) for k in covers])


class PatternQualityTests(unittest.TestCase):
    def test_five_independent_greedy_reference_cases(self):
        cases = [
            (["1", "2"], [pattern("A", 2, ["1", "2"])], [], ["A"], []),
            (["1", "2"], [pattern("A", 4, ["1", "2"]), pattern("B", 1, ["1"]),
                            pattern("C", 1, ["2"])], [], ["B", "C"], []),
            (["1"], [pattern("B", 1, ["1"]), pattern("A", 1, ["1"])], [], ["A"], []),
            (["1", "2"], [pattern("A", 9, ["1"]), pattern("B", 1, ["1", "2"])],
             ["A"], ["A", "B"], []),
            (["1", "2"], [pattern("A", 1, ["1"])], [], ["A"], ["2"]),
        ]
        for universe, patterns, mandatory, selected, remaining in cases:
            with self.subTest(selected=selected, remaining=remaining):
                result = reduction.greedy_reduce(universe, patterns, mandatory)
                self.assertEqual(result, dict(selected=selected, remaining=remaining))

    def test_separate_quality_rates_and_unknown_cost(self):
        p = pattern("A", 2, ["1"])
        quality = reduction.quality_metrics(["1", "2"], [p], quality_counts={
            "evidenceResolution": [3, 4], "conditionSplit": [1, 2],
            "observationMapping": [0, 0], "falseAlarm": [1, 10]})
        self.assertEqual(quality["obligationMappingRate"], 0.5)
        self.assertEqual(quality["evidenceResolutionRate"], 0.75)
        self.assertEqual(quality["conditionSplitRate"], 0.5)
        self.assertIsNone(quality["observationMappingRate"])
        self.assertEqual(quality["falseAlarmRate"], 0.1)
        self.assertEqual(quality["unprocessedCount"], 1)
        self.assertIsNone(quality["combinedScore"])
        self.assertIsNone(reduction.quality_metrics(["1"], [dict(p, cost=float("nan"))])["executionCost"])
        self.assertIsNone(reduction.quality_metrics(["1"], [dict(p, costUnit=None)])["executionCost"])

    def test_quality_evidence_must_match_run_scope(self):
        job = dict(runId="R", snapshotId="S", profileId="P", scopeDigest="D",
                   universe=["1"], patterns=[pattern("A", 1, ["1"])],
                   qualityEvidence=dict(snapshotId="S", profileId="P", scopeDigest="D",
                                        counts=dict(evidenceResolution=[1, 2])))
        self.assertEqual(run.evaluate(job)["quality"]["evidenceResolutionRate"], 0.5)
        for field in ("snapshotId", "profileId", "scopeDigest"):
            bad = dict(job, qualityEvidence=dict(job["qualityEvidence"], **{field: "other"}))
            quality = run.evaluate(bad)["quality"]
            self.assertIsNone(quality["evidenceResolutionRate"])
            self.assertEqual(quality["suppliedEvidenceStatus"], "unknown")

    def test_duplicate_mutation_ids_and_failed_controls_are_invalid(self):
        with self.assertRaises(ValueError):
            reduction.mutation_score([dict(id="M", state="killed"), dict(id="M", state="killed")])
        case = dict(id="M", mutationKind="rtl", expectedDetectionRefs=["C"])
        self.assertEqual(reduction.classify_mutation(case, dict(status="FAIL"), dict(status="timeout")), "invalid")
        self.assertEqual(reduction.classify_mutation(case, dict(status="PASS"), dict(status="timeout")), "timeout")


if __name__ == "__main__":
    unittest.main()
