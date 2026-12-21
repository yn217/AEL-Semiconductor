from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_ordering import analyze_ordering


def ev(time, kind, ident=None, **extra):
    event = dict(time=time, kind=kind, **extra)
    if ident is not None:
        event["id"] = ident
    return event


def contract(**extra):
    base = dict(acceptEvent="accept", responseEvent="resp", orderingRules=[])
    base.update(extra)
    return base


def codes(result, status=None):
    return [f["code"] for f in result["findings"] if status in (None, f["status"])]


class OrderingTest(unittest.TestCase):
    def test_clean_run_has_no_findings_and_is_not_verified(self):
        r = analyze_ordering(contract(), [ev(0, "accept", "A"), ev(1, "resp", "A")], True)
        self.assertEqual(r["findings"], [])
        self.assertFalse(r["behaviorVerified"])

    def test_id_reuse_is_distinguished_by_accept_sequence_and_epoch(self):
        r = analyze_ordering(contract(resetRule="flush"), [
            ev(0, "accept", "A"), ev(1, "resp", "A"), ev(2, "accept", "A"), ev(3, "reset"),
            ev(4, "accept", "A"), ev(5, "resp", "A")], True)
        keys = [i["transactionKey"] for i in r["instances"]]
        self.assertEqual(keys, ["A#0#1", "A#0#2", "A#1#3"])
        self.assertEqual(codes(r, "violation"), [])

    def test_extra_duplicate_and_missing_are_independent(self):
        r = analyze_ordering(contract(), [
            ev(0, "resp", "X"), ev(1, "accept", "A"), ev(2, "resp", "A"), ev(3, "resp", "A"),
            ev(4, "accept", "B")], True)
        self.assertEqual(codes(r, "violation"), ["extra_response", "duplicate_response", "missing_response"])

    def test_missing_is_unknown_while_observation_open(self):
        r = analyze_ordering(contract(), [ev(0, "accept", "A")])
        self.assertEqual(codes(r, "unknown"), ["missing_response"])
        self.assertEqual(codes(r, "violation"), [])

    def rules(self, same=None, diff=None):
        out = []
        if same:
            out.append(dict(scope="same_id", relation=same))
        if diff:
            out.append(dict(scope="different_id", relation=diff))
        return out

    def same_id_events(self):
        return [ev(0, "accept", "A"), ev(1, "accept", "A"), ev(2, "resp", "A", acceptSequence=2),
                ev(3, "resp", "A", acceptSequence=1)]

    def test_same_id_reorder_is_violation_when_in_order(self):  # ORD-D01
        r = analyze_ordering(contract(orderingRules=self.rules(same="in_order")), self.same_id_events(), True)
        self.assertEqual(codes(r, "violation"), ["same_id_order_violation"])

    def test_same_id_without_rule_is_unknown(self):
        r = analyze_ordering(contract(), self.same_id_events(), True)
        self.assertEqual(codes(r, "unknown"), ["same_id_reorder"])

    def test_same_id_without_reference_is_unobservable(self):
        r = analyze_ordering(contract(orderingRules=self.rules(same="in_order")), [
            ev(0, "accept", "A"), ev(1, "accept", "A"), ev(2, "resp", "A"), ev(3, "resp", "A")], True)
        self.assertEqual(codes(r, "unknown"), ["same_id_order_unobservable"])
        self.assertEqual(codes(r, "violation"), [])

    def diff_events(self):
        return [ev(0, "accept", "A"), ev(1, "accept", "B"), ev(2, "resp", "B"), ev(3, "resp", "A")]

    def test_different_id_reverse_is_legal_when_free(self):  # ORD-D02
        r = analyze_ordering(contract(orderingRules=self.rules(same="in_order", diff="free")),
                             self.diff_events(), True)
        self.assertEqual([(f["code"], f["status"]) for f in r["findings"]], [("different_id_reorder", "legal")])

    def test_different_id_reverse_violates_in_order_and_unknown_without_rule(self):
        r = analyze_ordering(contract(orderingRules=self.rules(diff="in_order")), self.diff_events(), True)
        self.assertEqual(codes(r, "violation"), ["different_id_reorder"])
        r = analyze_ordering(contract(), self.diff_events(), True)
        self.assertEqual(codes(r, "unknown"), ["different_id_reorder"])

    def test_rule_exceptions_make_result_unknown(self):
        rules = [dict(scope="different_id", relation="in_order", exceptions=["X"])]
        r = analyze_ordering(contract(orderingRules=rules), self.diff_events(), True)
        self.assertEqual(codes(r, "unknown"), ["different_id_reorder"])

    def reset_events(self):
        return [ev(0, "accept", "A"), ev(2, "reset"), ev(3, "resp", "A")]

    def test_old_response_after_flush_is_violation(self):  # ORD-D04
        r = analyze_ordering(contract(resetRule="flush"), self.reset_events(), True)
        self.assertEqual(codes(r, "violation"), ["stale_response_after_flush"])

    def test_retain_keeps_outstanding_across_reset(self):
        r = analyze_ordering(contract(resetRule="retain"), self.reset_events(), True)
        self.assertEqual(codes(r, "violation"), [])

    def test_unspecified_or_resend_reset_is_unknown(self):
        for rule in (None, "resend"):
            r = analyze_ordering(contract(resetRule=rule), self.reset_events(), True)
            self.assertEqual(codes(r, "violation"), [], rule)
            self.assertIn("reset", codes(r, "unknown") + codes(r, "legal"))
            self.assertEqual(len(codes(r, "unknown")) >= 1, True)

    def test_simultaneous_reset_is_flagged_unknown(self):
        r = analyze_ordering(contract(resetRule="flush"), [ev(0, "accept", "A"), ev(0, "reset")], True)
        self.assertIn("simultaneous_reset_boundary", codes(r, "unknown"))

    def retry_events(self):
        return [ev(0, "accept", "A"), ev(1, "accept", "A", retry=True), ev(2, "resp", "A")]

    def test_retry_same_identity_does_not_add_instance(self):
        r = analyze_ordering(contract(retryRule="same_identity"), self.retry_events(), True)
        self.assertEqual(len(r["instances"]), 1)
        self.assertEqual(r["instances"][0]["attempts"], 2)
        self.assertEqual(codes(r, "violation"), [])

    def test_retry_new_identity_adds_instance(self):
        r = analyze_ordering(contract(retryRule="new_identity"), self.retry_events(), True)
        self.assertEqual(len(r["instances"]), 2)
        self.assertEqual(codes(r, "violation"), ["missing_response"])

    def test_retry_without_rule_is_unknown_and_not_guessed(self):
        r = analyze_ordering(contract(), self.retry_events(), True)
        self.assertEqual(len(r["instances"]), 1)
        self.assertEqual(codes(r, "unknown"), ["retry_identity_unspecified"])
        self.assertEqual(codes(r, "violation"), [])

    def boundary_events(self):  # ORD-D05: limit 1, accept B and complete A in the same cycle
        return [ev(0, "accept", "A"), ev(1, "accept", "B"), ev(1, "resp", "A"), ev(2, "resp", "B")]

    def test_simultaneous_accept_complete_boundary(self):
        for measure, status in (("settled", "legal"), ("accept_first", "violation"), (None, "unknown")):
            r = analyze_ordering(contract(outstandingLimit=1, outstandingMeasure=measure),
                                 self.boundary_events(), True)
            statuses = [f["status"] for f in r["findings"]]
            self.assertEqual(statuses, [status], measure)
            self.assertEqual([s["settled"] for s in r["outstanding"]], [1, 1, 0])
            self.assertEqual([s["acceptFirst"] for s in r["outstanding"]], [1, 2, 1])

    def test_settled_count_over_limit_is_violation_for_any_measure(self):
        r = analyze_ordering(contract(outstandingLimit=1), [ev(0, "accept", "A"), ev(1, "accept", "B")])
        self.assertIn("outstanding_limit_exceeded", codes(r, "violation"))

    def test_no_limit_means_no_limit_finding(self):
        r = analyze_ordering(contract(), [ev(0, "accept", "A"), ev(1, "accept", "B")])
        self.assertNotIn("outstanding_limit_exceeded", codes(r))

    def test_invalid_inputs_are_rejected(self):
        bad = [(dict(), []), (contract(resetRule="drop"), []), (contract(outstandingLimit=-1), []),
               (contract(), [ev(2, "accept", "A"), ev(1, "accept", "B")]), (contract(), [ev(0, "accept")]),
               (contract(orderingRules=[dict(scope="same_id", relation="maybe")]),
                [ev(0, "accept", "A")])]
        for c, events in bad:
            with self.assertRaises(ValueError):
                analyze_ordering(c, events)


if __name__ == "__main__":
    unittest.main()
