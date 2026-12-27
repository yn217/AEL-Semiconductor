"""Fixed EXT-111 candidate coordinates and ordering controls."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from candidates.temporal_event_refs import compare_records, record_events

FIXTURE = json.loads((ROOT / "tests/contracts/temporal-event-ref-candidate-cases.json").read_text("utf8"))


class TemporalEventRefsCandidateTest(unittest.TestCase):
    def test_explicit_phases_and_edges(self):
        before = deepcopy(FIXTURE)
        records = record_events(FIXTURE["steps"], FIXTURE["expectations"])
        by_id = {r["id"]: r for r in records}
        self.assertEqual(by_id["PRE"]["event"], dict(domainRef="clk", localEdge=3, phase="pre_sample",
                                                    absoluteTick="900719925474099312345"))
        self.assertEqual(by_id["POST"]["sourceAnchorRefs"], ["spec#L3"])
        for case in FIXTURE["orders"]:
            with self.subTest(case=case):
                result = compare_records(by_id[case["left"]], by_id[case["right"]])
                self.assertEqual(result["order"], case["order"])
                if "sameEdge" in case:
                    self.assertEqual(result["sameEdge"], case["sameEdge"])
        self.assertEqual(FIXTURE, before)

    def test_missing_and_invalid_coordinates_remain_unknown(self):
        records = {r["id"]: r for r in record_events(FIXTURE["steps"], FIXTURE["expectations"])}
        for key, reason in (("NO_PHASE", "phase_unknown"), ("BAD_EDGE", "domain_or_edge_unknown"),
                            ("BAD_TICK", "absolute_tick_invalid")):
            self.assertEqual((records[key]["status"], records[key]["reason"], records[key]["event"]),
                             ("unknown", reason, None))

    def test_duplicate_references_are_not_silently_overwritten(self):
        steps = FIXTURE["steps"] + [dict(FIXTURE["steps"][0], edge=8)]
        records = record_events(steps, FIXTURE["expectations"][:1])
        self.assertEqual(records[0]["reason"], "step_missing_or_ambiguous")
        records = record_events(FIXTURE["steps"], FIXTURE["expectations"][:1] * 2)
        self.assertTrue(all(r["reason"] == "event_id_missing_or_ambiguous" for r in records))
        self.assertEqual(compare_records(records[0], records[1])["order"], "unknown")


if __name__ == "__main__":
    unittest.main()
