"""#374: hand-written docs/51 oracles on isolated synthetic event streams."""
import unittest

from sael.analysis.transaction_ordering import analyze_ordering, is_stale


def event(time, kind, ident=None, **kw):
    e = dict(time=time, kind=kind, **kw)
    if ident is not None:
        e["id"] = ident
    return e


def contract(**kw):
    return dict(dict(acceptEvent="accept", responseEvent="response", orderingRules=[],
                     snapshotId="S1", profileId="P1"), **kw)


def findings(c, events, complete=True):
    return [(f["code"], f["status"]) for f in analyze_ordering(c, events, complete)["findings"]]


class TransactionOrdering374(unittest.TestCase):
    def test_51_at_01_normal_and_limit_boundary(self):
        events = [event(0, "accept", "A"), event(1, "accept", "B"),
                  event(2, "response", "A"), event(3, "response", "B")]
        self.assertEqual(findings(contract(outstandingLimit=2), events), [])
        self.assertEqual(findings(contract(outstandingLimit=1), events),
                         [("outstanding_limit_exceeded", "violation")])

    def test_51_at_02_fault_with_rule_evidence(self):
        rule = dict(scope="same_id", relation="in_order", sourceAnchors=["SPEC-R"])
        events = [event(0, "accept", "A"), event(1, "accept", "A"),
                  event(2, "response", "A", acceptSequence=2), event(3, "response", "A", acceptSequence=1)]
        result = analyze_ordering(contract(orderingRules=[rule]), events, True)
        self.assertEqual(result["findings"][0]["status"], "violation")
        self.assertEqual(result["findings"][0]["sourceAnchors"], ["SPEC-R"])
        self.assertNotIn("sourceAnchors", analyze_ordering(contract(), events, True)["findings"][0])

    def test_51_at_03_unknown_and_explicit_free(self):
        events = [event(0, "accept", "A"), event(1, "accept", "B"),
                  event(2, "response", "B"), event(3, "response", "A")]
        self.assertEqual(findings(contract(), events), [("different_id_reorder", "unknown")])
        free = dict(scope="different_id", relation="free")
        self.assertEqual(findings(contract(orderingRules=[free]), events), [("different_id_reorder", "legal")])
        self.assertEqual(findings(contract(), [event(0, "accept", "A")], False), [("missing_response", "unknown")])

    def test_51_at_05_stale_evidence(self):
        result = analyze_ordering(contract(), [event(0, "accept", "A"), event(1, "response", "A")], True)
        self.assertFalse(is_stale(result, "S1", "P1"))
        self.assertTrue(is_stale(result, "S2", "P1"))
        self.assertTrue(is_stale(result, "S1", "P2"))

    def test_ord_d01_same_id_reversal(self):
        c = contract(orderingRules=[dict(scope="same_id", relation="in_order")])
        prefix = [event(0, "accept", "A"), event(1, "accept", "A")]
        self.assertEqual(findings(c, prefix + [event(2, "response", "A", acceptSequence=1),
                                              event(3, "response", "A", acceptSequence=2)]), [])
        self.assertEqual(findings(c, prefix + [event(2, "response", "A", acceptSequence=2),
                                              event(3, "response", "A", acceptSequence=1)]),
                         [("same_id_order_violation", "violation")])

    def test_ord_d02_different_id_reversal(self):
        events = [event(0, "accept", "A"), event(1, "accept", "B"),
                  event(2, "response", "B"), event(3, "response", "A")]
        for relation, status in (("free", "legal"), ("in_order", "violation")):
            c = contract(orderingRules=[dict(scope="different_id", relation=relation)])
            self.assertEqual(findings(c, events), [("different_id_reorder", status)])

    def test_ord_d03_duplicate_response(self):
        events = [event(0, "accept", "A"), event(1, "response", "A")]
        self.assertEqual(findings(contract(), events), [])
        self.assertEqual(findings(contract(), events + [event(2, "response", "A")]),
                         [("duplicate_response", "violation")])

    def test_ord_d04_flush_and_retain(self):
        events = [event(0, "accept", "A"), event(1, "reset"), event(2, "response", "A")]
        self.assertEqual(findings(contract(resetRule="flush"), events),
                         [("reset", "legal"), ("stale_response_after_flush", "violation")])
        self.assertEqual(findings(contract(resetRule="retain"), events), [("reset", "legal")])
        self.assertIn(("response_after_reset_unspecified", "unknown"), findings(contract(), events))

    def test_ord_d05_completion_boundary(self):
        events = [event(0, "accept", "A"), event(1, "accept", "B"),
                  event(1, "response", "A"), event(2, "response", "B")]
        for measure, expected in (("settled", "legal"), ("accept_first", "violation")):
            result = analyze_ordering(contract(outstandingLimit=1, outstandingMeasure=measure), events, True)
            self.assertEqual([(s["time"], s["settled"]) for s in result["outstanding"]], [(0, 1), (1, 1), (2, 0)])
            self.assertEqual([f["status"] for f in result["findings"]], [expected])
        self.assertEqual([f["status"] for f in analyze_ordering(contract(outstandingLimit=1), events)["findings"]],
                         ["unknown"])


if __name__ == "__main__":
    unittest.main()
