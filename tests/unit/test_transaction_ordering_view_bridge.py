from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sael.analysis.transaction_ordering_view_bridge import analyze_ordering_view


def event(seq, kind, ident=None, **extra):
    return dict(seq=seq, kind=kind, id=ident, **extra)


class OrderingViewBridgeTest(unittest.TestCase):
    def test_reorder_uses_core_rule_and_preserves_anchor(self):
        anchor = dict(file="spec.md", line=9)
        contract = dict(snapshot="s", profile="p", orderingRules=[
            dict(scope="different-id", relation="free", exceptions=[], sourceAnchors=[anchor])])
        result = analyze_ordering_view(contract, [
            event(0, "accept", "A"), event(1, "accept", "B"),
            event(2, "response", "B"), event(3, "complete", "A")], observation_complete=True)
        finding = result["findings"][0]
        self.assertEqual((finding["kind"], finding["status"]), ("different-id-order-legal", "legal"))
        self.assertEqual(finding["sourceAnchors"], [anchor])
        self.assertEqual(result["orderingAnalysis"]["snapshotId"], "s")
        self.assertEqual(result["outstandingSet"], [])
        self.assertFalse(result["behaviorVerified"])

    def test_missing_exceptions_and_retry_are_unknown(self):
        contract = dict(orderingRules=[dict(scope="same-id", relation="in-order")])
        result = analyze_ordering_view(contract, [
            event(0, "accept", "A"), event(1, "accept", "A"),
            event(2, "complete", "A", acceptSequence=2), event(3, "accept", "B", retry=True)])
        self.assertTrue(all(f["kind"] == "unknown" for f in result["findings"]))
        self.assertIn("same_id_reorder", [f["code"] for f in result["orderingAnalysis"]["findings"]])
        self.assertIn("retry_identity_unspecified", [f["code"] for f in result["orderingAnalysis"]["findings"]])

    def test_simultaneous_measure_and_reset_uncertainty(self):
        events = [event(0, "accept", "A"), event(1, "accept", "B"), event(1, "complete", "A")]
        result = analyze_ordering_view({}, events)
        self.assertFalse(result["outstanding"][1]["known"])
        measured = analyze_ordering_view(dict(simultaneousRule="accept-first"), events)
        self.assertEqual(measured["outstanding"][1]["count"], 2)
        reset = analyze_ordering_view(dict(resetRule="flush"), [
            event(0, "accept", "A"), event(1, "reset"), event(1, "complete", "A")], observation_complete=True)
        self.assertTrue(reset["orderingAnalysis"]["stateUncertain"])
        self.assertFalse(any(f["status"] == "violation" for f in reset["orderingAnalysis"]["findings"]))

    def test_invalid_event_order_and_ids_rejected(self):
        with self.assertRaises(ValueError):
            analyze_ordering_view({}, [event(2, "accept", "A"), event(1, "complete", "A")])
        with self.assertRaises(ValueError):
            analyze_ordering_view({}, [event(0, "accept", [])])


if __name__ == "__main__":
    unittest.main()
