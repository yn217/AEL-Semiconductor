"""Scoped approved evidence and conservative RTL constraint comparison."""
import tests  # checkout bootstrap
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.analysis.rtl_intent_comparison import compare_candidate

CANDIDATE = dict(snapshotId="S1", profileId="P1", writeRefs=["accept"], effectRefs=[], assignedValue="write && !full",
                 composedGuard=dict(text="1"))
SPEC = dict(approved=True, evidenceRef="REVIEW", snapshotId="S1", profileId="P1",
            searchComplete=True, expectations=[
                dict(id="REQ-1", evidenceRef="REVIEW#REQ-1", signal="accept", kind="necessary_guard",
                     expression="!full", booleanSignals=["write", "full"])])


def compare(candidate=CANDIDATE, spec=SPEC):
    return compare_candidate(candidate, spec, "S1", "P1")


class ComparisonContractTest(unittest.TestCase):
    def test_unbound_candidate_cannot_match_current_specification(self):
        unbound = dict(CANDIDATE)
        del unbound['snapshotId']
        self.assertEqual(compare(unbound)["result"], "unknown")
        self.assertEqual(compare(dict(CANDIDATE, profileId="old"))["result"], "unknown")
        self.assertEqual(compare(CANDIDATE, None)["result"], "incomplete_search")

    def test_necessary_condition_is_implication_and_fault_is_only_a_candidate(self):
        self.assertEqual(compare()["result"], "matches_candidate")
        bad = dict(CANDIDATE, assignedValue="write && full")
        result = compare(bad)
        self.assertEqual(result["result"], "diff_candidate")
        self.assertEqual(set(result["classificationCandidates"]), {"spec_gap", "rtl_defect", "interpretation_difference"})
        self.assertIsNone(result["classification"])
        self.assertIsNone(result["specChange"])
        self.assertIn("design_proposal", result["adoption"])
        self.assertEqual(compare(dict(CANDIDATE, assignedValue="1'b0"))["result"], "unknown")

    def test_unapproved_stale_missing_or_untyped_evidence_never_matches(self):
        for bad in ("only when `!full`", dict(SPEC, approved=False), dict(SPEC, evidenceRef=None),
                    dict(SPEC, snapshotId="S0"), dict(SPEC, profileId="P0"),
                    dict(SPEC, expectations=None)):
            self.assertEqual(compare(spec=bad)["result"], "unknown")
        bad = copy.deepcopy(SPEC)
        bad["expectations"][0]["booleanSignals"] = ["write"]
        self.assertEqual(compare(spec=bad)["result"], "unknown")
        self.assertEqual(compare(dict(CANDIDATE, assignedValue="write + full"))["result"], "unknown")

    def test_no_match_distinguishes_incomplete_search(self):
        candidate = dict(CANDIDATE, writeRefs=["other"])
        self.assertEqual(compare(candidate)["result"], "no_spec_found")
        self.assertEqual(compare(candidate, dict(SPEC, searchComplete=False))["result"], "incomplete_search")

    def test_guard_and_assignment_constraints_are_distinct(self):
        spec = copy.deepcopy(SPEC)
        spec["expectations"][0].update(kind="guard_equivalent", expression="!full")
        self.assertEqual(compare(spec=spec)["result"], "diff_candidate")
        candidate = dict(CANDIDATE, composedGuard=dict(text="!full"))
        self.assertEqual(compare(candidate, spec)["result"], "matches_candidate")
        spec["expectations"][0].update(kind="assignment_value", expression="write", when="!full")
        self.assertEqual(compare(candidate, spec)["result"], "matches_candidate")


if __name__ == "__main__":
    unittest.main()
