"""docs/51 section 7 / 9.5 acceptance (51-AT-01..05, ORD-D01..D05) on isolated in-memory fixtures.

Expected values are written by hand from the docs/51 rules, not copied from analyzer output.
Items the Core does not implement yet (AT-04, AT-05) fail on purpose; they are not skipped.
"""
from pathlib import Path
import copy
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import transaction_ordering
from transaction_ordering import analyze_ordering


def ev(time, kind, ident=None, **extra):
    e = dict(time=time, kind=kind, **extra)
    if ident is not None:
        e["id"] = ident
    return e


def contract(**extra):
    base = dict(acceptEvent="accept", responseEvent="resp", orderingRules=[])
    base.update(extra)
    return base


SAME_IN_ORDER = [dict(scope="same_id", relation="in_order")]
DIFF_FREE = [dict(scope="different_id", relation="free")]
DIFF_IN_ORDER = [dict(scope="different_id", relation="in_order")]


def pairs(result):
    return [(f["code"], f["status"]) for f in result["findings"]]


def run(c, events, complete=True):
    return analyze_ordering(c, events, complete)


class OrdD01(unittest.TestCase):
    """Same-ID reversal: violation when in-order is stated; pair with a legal in-order run."""

    def test_normal(self):
        r = run(contract(orderingRules=SAME_IN_ORDER), [
            ev(0, "accept", "A"), ev(1, "accept", "A"),
            ev(2, "resp", "A", acceptSequence=1), ev(3, "resp", "A", acceptSequence=2)])
        self.assertEqual(pairs(r), [])

    def test_fault(self):
        r = run(contract(orderingRules=SAME_IN_ORDER), [
            ev(0, "accept", "A"), ev(1, "accept", "A"),
            ev(2, "resp", "A", acceptSequence=2), ev(3, "resp", "A", acceptSequence=1)])
        self.assertEqual(pairs(r), [("same_id_order_violation", "violation")])
        self.assertEqual(r["findings"][0]["transactionKey"], "A#0#2")
        self.assertEqual(r["findings"][0]["overtook"], "A#0#1")


class OrdD02(unittest.TestCase):
    """Different-ID reversal: legal when free; violation when the contract says in-order."""

    EVENTS = [ev(0, "accept", "A"), ev(1, "accept", "B"), ev(2, "resp", "B"), ev(3, "resp", "A")]

    def test_normal(self):
        r = run(contract(orderingRules=DIFF_FREE), self.EVENTS)
        self.assertEqual(pairs(r), [("different_id_reorder", "legal")])

    def test_fault(self):
        r = run(contract(orderingRules=DIFF_IN_ORDER), self.EVENTS)
        self.assertEqual(pairs(r), [("different_id_reorder", "violation")])


class OrdD03(unittest.TestCase):
    def test_normal(self):
        r = run(contract(), [ev(0, "accept", "A"), ev(1, "resp", "A")])
        self.assertEqual(pairs(r), [])

    def test_fault(self):
        r = run(contract(), [ev(0, "accept", "A"), ev(1, "resp", "A"), ev(2, "resp", "A")])
        self.assertEqual(pairs(r), [("duplicate_response", "violation")])
        self.assertEqual(r["findings"][0]["time"], 2)


class OrdD04(unittest.TestCase):
    EVENTS = [ev(0, "accept", "A"), ev(2, "reset"), ev(3, "resp", "A")]

    def test_normal_retain_keeps_response_legal(self):
        r = run(contract(resetRule="retain"), self.EVENTS)
        self.assertEqual([p for p in pairs(r) if p[1] == "violation"], [])
        self.assertEqual(r["instances"][0]["status"], "completed")

    def test_fault_flush_makes_old_response_violation(self):
        r = run(contract(resetRule="flush"), self.EVENTS)
        self.assertEqual(pairs(r), [("reset", "legal"), ("stale_response_after_flush", "violation")])

    def test_unspecified_rule_is_unknown_not_violation(self):
        r = run(contract(), self.EVENTS)
        self.assertEqual([p for p in pairs(r) if p[1] == "violation"], [])
        self.assertIn(("response_after_reset_unspecified", "unknown"), pairs(r))


class OrdD05(unittest.TestCase):
    EVENTS = [ev(0, "accept", "A"), ev(1, "accept", "B"), ev(1, "resp", "A"), ev(2, "resp", "B")]

    def test_normal_settled_measure(self):
        r = run(contract(outstandingLimit=1, outstandingMeasure="settled"), self.EVENTS)
        self.assertEqual([(s["time"], s["settled"]) for s in r["outstanding"]], [(0, 1), (1, 1), (2, 0)])
        self.assertEqual([f["status"] for f in r["findings"]], ["legal"])

    def test_fault_accept_first_measure(self):
        r = run(contract(outstandingLimit=1, outstandingMeasure="accept_first"), self.EVENTS)
        self.assertEqual([(s["time"], s["acceptFirst"]) for s in r["outstanding"]], [(0, 1), (1, 2), (2, 1)])
        self.assertEqual([f["status"] for f in r["findings"]], ["violation"])

    def test_unstated_measure_is_unknown(self):
        r = run(contract(outstandingLimit=1), self.EVENTS)
        self.assertEqual([f["status"] for f in r["findings"]], ["unknown"])


class At01(unittest.TestCase):
    """Normal and boundary conditions against hand-built oracles."""

    def test_normal_interleaved_ids_have_no_findings_and_correct_keys(self):
        r = run(contract(orderingRules=SAME_IN_ORDER + DIFF_FREE), [
            ev(0, "accept", "A"), ev(1, "accept", "B"), ev(2, "resp", "A"), ev(3, "resp", "B")])
        self.assertEqual(pairs(r), [])
        self.assertEqual([i["transactionKey"] for i in r["instances"]], ["A#0#1", "B#0#2"])

    def test_boundary_limit_reached_but_not_exceeded(self):
        r = run(contract(outstandingLimit=2), [
            ev(0, "accept", "A"), ev(1, "accept", "B"), ev(2, "resp", "A"), ev(3, "resp", "B")])
        self.assertEqual(pairs(r), [])
        self.assertEqual(max(s["settled"] for s in r["outstanding"]), 2)

    def test_boundary_limit_exceeded_by_one(self):
        r = run(contract(outstandingLimit=1), [
            ev(0, "accept", "A"), ev(1, "accept", "B"), ev(2, "resp", "A"), ev(3, "resp", "B")])
        self.assertEqual(pairs(r), [("outstanding_limit_exceeded", "violation")])

    def test_no_simultaneous_finding_without_same_time_accept(self):
        r = run(contract(outstandingLimit=0, outstandingMeasure="settled"), [
            ev(0, "accept", "A"), ev(1, "resp", "A")])
        self.assertEqual(pairs(r), [("outstanding_limit_exceeded", "violation")])

    def test_id_reuse_after_completion_is_separate_instance(self):
        r = run(contract(), [ev(0, "accept", "A"), ev(1, "resp", "A"),
                             ev(2, "accept", "A"), ev(3, "resp", "A")])
        self.assertEqual([i["transactionKey"] for i in r["instances"]], ["A#0#1", "A#0#2"])
        self.assertEqual(pairs(r), [])


class At02(unittest.TestCase):
    """Fault injection: each injected defect is detected with evidence (time and instance/id)."""

    BASE = [ev(0, "accept", "A"), ev(1, "accept", "B"), ev(2, "resp", "A"), ev(3, "resp", "B")]

    def test_clean_base_passes(self):
        self.assertEqual(pairs(run(contract(), self.BASE)), [])

    def test_missing_response_detected_with_evidence(self):
        r = run(contract(), self.BASE[:3])
        self.assertEqual(pairs(r), [("missing_response", "violation")])
        self.assertEqual(r["findings"][0]["transactionKey"], "B#0#2")

    def test_extra_response_detected_with_evidence(self):
        r = run(contract(), [ev(0, "resp", "Z")] + self.BASE[:0] + [ev(1, "accept", "A"), ev(2, "resp", "A")])
        self.assertEqual(pairs(r), [("extra_response", "violation")])
        self.assertEqual((r["findings"][0]["id"], r["findings"][0]["time"]), ("Z", 0))

    def test_duplicate_response_detected(self):
        r = run(contract(), self.BASE + [ev(4, "resp", "B")])
        self.assertEqual(pairs(r), [("duplicate_response", "violation")])

    def test_ordering_defect_detected(self):
        r = run(contract(orderingRules=DIFF_IN_ORDER), [self.BASE[0], self.BASE[1], ev(2, "resp", "B"), ev(3, "resp", "A")])
        self.assertEqual(pairs(r), [("different_id_reorder", "violation")])
        self.assertEqual(r["findings"][0]["overtook"], "A#0#1")


class At03(unittest.TestCase):
    """Unknown / undecided / legal are never merged into violation or into each other."""

    def test_missing_while_observation_open_is_unknown(self):
        r = run(contract(), [ev(0, "accept", "A")], complete=False)
        self.assertEqual(pairs(r), [("missing_response", "unknown")])

    def test_missing_after_complete_observation_is_violation(self):
        r = run(contract(), [ev(0, "accept", "A")], complete=True)
        self.assertEqual(pairs(r), [("missing_response", "violation")])

    def test_unstated_ordering_rule_is_unknown(self):
        r = run(contract(), [ev(0, "accept", "A"), ev(1, "accept", "B"), ev(2, "resp", "B"), ev(3, "resp", "A")])
        self.assertEqual(pairs(r), [("different_id_reorder", "unknown")])

    def test_rule_with_exception_is_unknown_not_legal(self):
        rules = [dict(scope="different_id", relation="free", exceptions=["B"])]
        r = run(contract(orderingRules=rules), [ev(0, "accept", "A"), ev(1, "accept", "B"),
                                                ev(2, "resp", "B"), ev(3, "resp", "A")])
        self.assertEqual(pairs(r), [("different_id_reorder", "unknown")])

    def test_retry_unspecified_is_unknown_and_never_passes_behavior(self):
        r = run(contract(), [ev(0, "accept", "A"), ev(1, "accept", "A", retry=True), ev(2, "resp", "A")])
        self.assertEqual(pairs(r), [("retry_identity_unspecified", "unknown")])
        self.assertFalse(r["behaviorVerified"])

    def test_clean_run_is_not_declared_verified(self):
        r = run(contract(), [ev(0, "accept", "A"), ev(1, "resp", "A")])
        self.assertFalse(r["behaviorVerified"])


class At04(unittest.TestCase):
    def test_monitor_comparison_preserves_missing_and_extra_findings(self):
        result = dict(findings=[dict(id="A", kind="extra-response"),
                                dict(id="B", kind="duplicate-response"),
                                dict(id="C", kind="unknown")])
        report = [dict(id="A", kind="extra-response"), dict(id="D", kind="missing-response")]
        comparison = transaction_ordering.compare_reports(result, report)
        self.assertEqual(comparison["match"], [dict(id="A", kind="extra-response")])
        self.assertEqual(comparison["coreOnly"], [dict(id="B", kind="duplicate-response")])
        self.assertEqual(comparison["reportOnly"], [dict(id="D", kind="missing-response")])
        self.assertEqual(transaction_ordering.compare_reports(result, None)["state"], "unknown")

    """GUI bidirectional navigation needs source anchors on findings and a viewer entry point."""

    def test_rule_without_anchors_gives_finding_without_anchors(self):
        r = run(contract(orderingRules=SAME_IN_ORDER), [
            ev(0, "accept", "A"), ev(1, "accept", "A"),
            ev(2, "resp", "A", acceptSequence=2), ev(3, "resp", "A", acceptSequence=1)])
        self.assertNotIn("sourceAnchors", r["findings"][0])

    def test_findings_carry_source_anchors_for_navigation(self):
        c = contract(orderingRules=[dict(scope="same_id", relation="in_order",
                                         sourceAnchors=[dict(file="spec.md", line=10)])])
        r = run(c, [ev(0, "accept", "A"), ev(1, "accept", "A"),
                    ev(2, "resp", "A", acceptSequence=2), ev(3, "resp", "A", acceptSequence=1)])
        self.assertEqual(r["findings"][0]["status"], "violation")
        self.assertEqual(r["findings"][0].get("sourceAnchors"), [dict(file="spec.md", line=10)])

    def test_viewer_has_ordering_navigation(self):
        root = Path(__file__).resolve().parents[1]
        hits = [p for p in (root / "viewer").rglob("*") if p.is_file() and p.suffix in (".js", ".html", ".mjs")
                and "transaction_ordering" in p.read_text(encoding="utf-8", errors="ignore")]
        self.assertTrue(hits, "no viewer/API consumer of transaction ordering results")


class At04Draft(unittest.TestCase):
    RULES = [dict(scope="same-id", relation="in-order", exceptions=[], sourceAnchors=[dict(file="spec.md", line=10)])]
    EVENTS = [dict(seq=0, kind="accept", id="A"), dict(seq=1, kind="accept", id="A"),
              dict(seq=2, kind="complete", id="A", acceptSequence=2)]

    def test_draft_violation_carries_rule_anchor(self):
        r = transaction_ordering.analyze(dict(orderingRules=self.RULES), self.EVENTS)
        f = [x for x in r["findings"] if x["kind"] == "same-id-order-violation"]
        self.assertEqual(f[0]["sourceAnchors"], [dict(file="spec.md", line=10)])

    def test_draft_violation_without_anchor_has_none(self):
        rules = [dict(scope="same-id", relation="in-order", exceptions=[])]
        r = transaction_ordering.analyze(dict(orderingRules=rules), self.EVENTS)
        f = [x for x in r["findings"] if x["kind"] == "same-id-order-violation"]
        self.assertNotIn("sourceAnchors", f[0])


class At05(unittest.TestCase):
    """Changing profile or snapshot must stop old evidence from counting as current pass."""

    def test_result_is_bound_to_snapshot_and_profile(self):
        r = run(contract(snapshotId="s1", profileId="p1"), [ev(0, "accept", "A"), ev(1, "resp", "A")])
        self.assertEqual((r.get("snapshotId"), r.get("profileId")), ("s1", "p1"))

    def test_staleness_check_exists(self):
        self.assertTrue(hasattr(transaction_ordering, "is_stale"), "no staleness check for ordering evidence")

    def test_staleness_detects_snapshot_and_profile_change(self):
        r = run(contract(snapshotId="s1", profileId="p1"), [ev(0, "accept", "A"), ev(1, "resp", "A")])
        self.assertFalse(transaction_ordering.is_stale(r, "s1", "p1"))
        self.assertTrue(transaction_ordering.is_stale(r, "s2", "p1"))
        self.assertTrue(transaction_ordering.is_stale(r, "s1", "p2"))

    def test_unbound_result_is_stale(self):
        r = run(contract(), [ev(0, "accept", "A"), ev(1, "resp", "A")])
        self.assertTrue(transaction_ordering.is_stale(r, "s1", "p1"))


if __name__ == "__main__":
    unittest.main()
