from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from transaction_ordering import analyze, analyze_ordering
import transaction_ordering as ordering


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
    def test_unrecognized_event_is_reported_as_unknown(self):
        result = analyze_ordering(contract(), [ev(0, "accept", "A"), ev(1, "unmapped", "A"),
                                               ev(2, "resp", "A")], True)
        self.assertIn("event_rule_unspecified", codes(result, "unknown"))
        self.assertEqual(codes(result, "violation"), [])

    def test_report_comparison_is_structural_and_missing_data_is_unknown(self):
        result = dict(findings=[dict(id="A", kind="extra-response"), dict(id="B", kind="unknown")])
        report = [dict(id="A", kind="extra-response"), dict(id="C", kind="duplicate-response")]
        cmp = ordering.compare_reports(result, report)
        self.assertEqual(cmp["state"], "compared")
        self.assertEqual(cmp["match"], [dict(id="A", kind="extra-response")])
        self.assertEqual(cmp["reportOnly"], [dict(id="C", kind="duplicate-response")])
        self.assertEqual(ordering.compare_reports(result, None)["state"], "unknown")
        self.assertEqual(ordering.compare_reports(result, [None])["state"], "unknown")

    def test_simultaneous_reset_does_not_prove_later_violations(self):
        result = analyze_ordering(contract(resetRule="flush"), [
            ev(0, "accept", "A"), ev(1, "reset"), ev(1, "resp", "A"), ev(2, "resp", "B")], True)
        self.assertTrue(result["stateUncertain"])
        self.assertEqual(codes(result, "violation"), [])
        self.assertIn("simultaneous_reset_boundary", codes(result, "unknown"))

    def test_conflicting_rule_declarations_are_not_ranked(self):
        rules = [dict(scope="same_id", relation="in_order"), dict(scope="same_id", relation="free")]
        result = analyze_ordering(contract(orderingRules=rules), self.same_id_events(), True)
        self.assertEqual(codes(result, "unknown"), ["same_id_reorder"])
        self.assertIsNone(ordering._draft_rule(dict(orderingRules=[
            dict(scope="same-id", relation="in-order"), dict(scope="same-id", relation="free")]), "same-id"))

    def test_invalid_event_identity_and_negative_time_are_rejected(self):
        with self.assertRaises(ValueError):
            analyze_ordering(contract(responseEvent="accept"), [])
        with self.assertRaises(ValueError):
            analyze_ordering(contract(), [ev(-1, "accept", "A")])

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


def dev(seq, kind, id=None, **k):
    return {"seq": seq, "kind": kind, "id": id, **k}


def dkinds(r):
    return [f["kind"] for f in r["findings"]]


DRAFT = {"snapshot": "s1", "profile": "p", "outstandingLimit": 4,
     "simultaneousRule": "complete-first", "resetRule": "flush",
     "orderingRules": [{"scope": "same-id", "relation": "in-order", "exceptions": []},
                       {"scope": "different-id", "relation": "free", "exceptions": []}]}


class AbortTest(unittest.TestCase):
    def test_abort_is_unknown_and_does_not_drop_outstanding(self):
        result = analyze_ordering(contract(resetRule="flush"), [
            ev(0, "accept", "A"), ev(1, "abort", "A"), ev(2, "resp", "A")], True)
        self.assertEqual(codes(result, "unknown"), ["abort_rule_unspecified"])
        self.assertEqual(codes(result, "violation"), [])
        self.assertEqual(result["outstanding"][-1]["settled"], 0)

    def test_abort_without_open_transaction_is_not_an_extra_response(self):
        result = analyze_ordering(contract(), [ev(0, "abort", "A"), ev(1, "accept", "A"), ev(2, "resp", "A")], True)
        self.assertEqual(codes(result, "unknown"), ["abort_rule_unspecified"])
        self.assertNotIn("extra_response", codes(result))


class DraftOrderingTest(unittest.TestCase):
    def test_d01_same_id_reverse(self):
        r = analyze(DRAFT, [dev(1, "accept", "A"), dev(2, "accept", "A"),
                        dev(3, "complete", "A", acceptSequence=2)])
        self.assertIn("same-id-order-violation", dkinds(r))

    def test_d02_diff_id_reverse_legal(self):
        r = analyze(DRAFT, [dev(1, "accept", "A"), dev(2, "accept", "B"),
                        dev(3, "complete", "B"), dev(4, "complete", "A")])
        self.assertEqual(dkinds(r), [])
        self.assertEqual(r["outstandingSet"], [])

    def test_diff_id_reverse_in_order_rule(self):
        c = {**DRAFT, "orderingRules": [{"scope": "different-id", "relation": "in-order", "exceptions": []},
                                    {"scope": "same-id", "relation": "in-order", "exceptions": []}]}
        r = analyze(c, [dev(1, "accept", "A"), dev(2, "accept", "B"), dev(3, "complete", "B")])
        self.assertEqual(dkinds(r), ["different-id-order-violation"])

    def test_listed_exception_makes_order_result_unknown(self):
        c = {**DRAFT, "orderingRules": [{"scope": "same-id", "relation": "in-order", "exceptions": ["A"]},
                                    {"scope": "different-id", "relation": "free", "exceptions": []}]}
        r = analyze(c, [dev(1, "accept", "A"), dev(2, "accept", "A"), dev(3, "complete", "A", acceptSequence=2)])
        self.assertNotIn("same-id-order-violation", dkinds(r))
        self.assertIn("unknown", dkinds(r))

    def test_unknown_exceptions_are_not_taken_as_none(self):
        c = {**DRAFT, "orderingRules": [{"scope": "different-id", "relation": "free",
                                    "exceptions": {"state": "unknown"}}, {"scope": "same-id", "relation": "in-order",
                                                                          "exceptions": []}]}
        r = analyze(c, [dev(1, "accept", "A"), dev(2, "accept", "B"), dev(3, "complete", "B"), dev(4, "complete", "A")])
        self.assertIn("unknown", dkinds(r))
        self.assertNotIn("different-id-order-violation", dkinds(r))

    def test_retry_without_identity_rule_is_unknown_and_not_counted(self):
        c = {**DRAFT, "retryRule": None}
        r = analyze(c, [dev(1, "accept", "A"), dev(2, "accept", "A", retry=True), dev(3, "complete", "A")])
        self.assertEqual([t["acceptSequence"] for t in r["instances"]], [1])
        self.assertIn("unknown", dkinds(r))
        self.assertNotIn("extra-response", dkinds(r))

    def test_retry_same_identity_attaches_to_original(self):
        c = {**DRAFT, "retryRule": "same_identity"}
        r = analyze(c, [dev(1, "accept", "A"), dev(2, "accept", "A", retry=True), dev(3, "complete", "A")])
        self.assertEqual([t["acceptSequence"] for t in r["instances"]], [1])
        self.assertEqual(dkinds(r), [])

    def test_retry_same_identity_without_original_is_unknown(self):
        c = {**DRAFT, "retryRule": "same_identity"}
        r = analyze(c, [dev(1, "accept", "A", retry=True), dev(2, "complete", "A")])
        self.assertEqual(r["instances"], [])
        self.assertIn("unknown", dkinds(r))
        self.assertNotIn("extra-response", dkinds(r))

    def test_unrecognised_retry_rule_value_is_unknown_not_new_instance(self):
        c = {**DRAFT, "retryRule": "by_sequence"}
        r = analyze(c, [dev(1, "accept", "A"), dev(2, "accept", "A", retry=True)])
        self.assertEqual([t["acceptSequence"] for t in r["instances"]], [1])
        self.assertIn("unknown", dkinds(r))

    def test_d03_duplicate_and_extra(self):
        r = analyze(DRAFT, [dev(1, "accept", "A"), dev(2, "complete", "A"),
                        dev(3, "complete", "A"), dev(4, "complete", "Z")])
        self.assertEqual(dkinds(r), ["duplicate-response", "extra-response"])

    def test_d04_reset_flush_and_undefined(self):
        evs = [dev(1, "accept", "A"), dev(2, "reset"), dev(3, "complete", "A")]
        self.assertEqual(dkinds(analyze(DRAFT, evs)), ["stale-response-after-flush"])
        r = analyze({**DRAFT, "resetRule": None}, evs)
        self.assertIn("unknown", dkinds(r))
        self.assertNotIn("stale-response-after-flush", dkinds(r))
        self.assertEqual(dkinds(analyze({**DRAFT, "resetRule": "retain"}, evs)), [])

    def test_response_after_undefined_reset_is_unknown_not_extra(self):
        evs = [dev(1, "accept", "A"), dev(2, "reset"), dev(3, "complete", "A")]
        r = analyze({**DRAFT, "resetRule": None}, evs)
        self.assertNotIn("extra-response", dkinds(r))
        self.assertGreaterEqual(dkinds(r).count("unknown"), 2)

    def test_d05_boundary_outstanding(self):
        evs = [dev(1, "accept", "A"), dev(2, "accept", "B"), dev(2, "complete", "A")]
        r = analyze({**DRAFT, "outstandingLimit": 1}, evs)
        self.assertEqual([o["count"] for o in r["outstanding"]], [1, 2, 1])
        self.assertTrue(all(o["known"] for o in r["outstanding"]))
        r = analyze({**DRAFT, "simultaneousRule": None}, evs)
        self.assertFalse(r["outstanding"][1]["known"])
        self.assertIn("unknown", dkinds(r))

    def test_undefined_rules_are_unknown(self):
        c = {"snapshot": "s", "profile": "p"}
        r = analyze(c, [dev(1, "accept", "A"), dev(2, "accept", "B"), dev(3, "complete", "B")])
        self.assertEqual(dkinds(r), ["unknown"])
        r = analyze(c, [dev(1, "accept", "A"), dev(2, "weird", "A")])
        self.assertEqual(dkinds(r), ["unknown"])

    def test_limit_and_id_reuse(self):
        r = analyze({**DRAFT, "outstandingLimit": 1}, [dev(1, "accept", "A"), dev(2, "accept", "B")])
        self.assertEqual(dkinds(r), ["outstanding-exceeded"])
        r = analyze(DRAFT, [dev(1, "accept", "A"), dev(2, "complete", "A"), dev(3, "accept", "A")])
        self.assertEqual([t["epoch"] for t in r["instances"]], [0, 1])
        self.assertEqual(len(r["outstandingSet"]), 1)


if __name__ == "__main__":
    unittest.main()
