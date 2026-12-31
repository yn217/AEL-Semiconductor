"""Independent docs/51 §9.5 ordering acceptance fixtures."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sael.analysis.transaction_ordering import analyze_ordering, is_stale


def event(time, kind, ident=None, **fields):
    return dict(time=time, kind=kind, id=ident, **fields)


def contract(**fields):
    return dict(acceptEvent="accept", responseEvent="response", **fields)


def findings(result, status):
    return [f["code"] for f in result["findings"] if f["status"] == status]


class OrderingAcceptance(unittest.TestCase):
    def test_d01_same_id_reverse_and_control(self):
        c = contract(orderingRules=[dict(scope="same_id", relation="in_order")])
        events = [event(0, "accept", "A"), event(1, "accept", "A"),
                  event(2, "response", "A", acceptSequence=2), event(3, "response", "A", acceptSequence=1)]
        self.assertIn("same_id_order_violation", findings(analyze_ordering(c, events, True), "violation"))
        events[2]["acceptSequence"], events[3]["acceptSequence"] = 1, 2
        self.assertEqual(findings(analyze_ordering(c, events, True), "violation"), [])

    def test_d02_different_id_reverse_free_and_ordered(self):
        events = [event(0, "accept", "A"), event(1, "accept", "B"),
                  event(2, "response", "B"), event(3, "response", "A")]
        for relation, status in (("free", "legal"), ("in_order", "violation")):
            c = contract(orderingRules=[dict(scope="different_id", relation=relation)])
            self.assertIn("different_id_reorder", findings(analyze_ordering(c, events, True), status))

    def test_d03_duplicate_and_d04_flush(self):
        events = [event(0, "accept", "A"), event(1, "response", "A"), event(2, "response", "A")]
        self.assertIn("duplicate_response", findings(analyze_ordering(contract(), events, True), "violation"))
        events[1] = event(1, "reset")
        self.assertIn("stale_response_after_flush",
                      findings(analyze_ordering(contract(resetRule="flush"), events[:2] + [event(2, "response", "A")], True),
                               "violation"))

    def test_d05_and_at03_simultaneous_measure(self):
        events = [event(0, "accept", "A"), event(1, "accept", "B"), event(1, "response", "A"),
                  event(2, "response", "B")]
        for measure, status in (("settled", "legal"), ("accept_first", "violation"), (None, "unknown")):
            result = analyze_ordering(contract(outstandingLimit=1, outstandingMeasure=measure), events, True)
            self.assertEqual(result["outstanding"][1]["settled"], 1)
            self.assertTrue(findings(result, status))

    def test_at05_stale_evidence(self):
        evidence = dict(snapshotId="S", profileId="P")
        self.assertFalse(is_stale(evidence, "S", "P"))
        self.assertTrue(is_stale(evidence, "S2", "P"))
        self.assertTrue(is_stale(evidence, "S", "P2"))
