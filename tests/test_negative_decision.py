from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from negative_decision import (applicability_issues, compare_review, coverage, decision_diagnostics, decision_issues,
                               evaluate_condition, is_stale, rediscover_requirement, review_packet, search_outcome,
                               search_trace_status, transition)

DEC = dict(obligationId="OBL-024", occurrenceId="OCC-001", perspectiveId="PER-024", perspectiveRevision=1,
           disposition="NO_REQUIREMENT",
           negativeDecision=dict(scope="LOCAL_OCCURRENCE", reasonCode="NO_LOCAL_NORMATIVE_STATEMENT",
                                 reason="Write受理時のPointer更新のみ規定", evidenceRefs=["EVID-001"],
                                 searchedOccurrenceRefs=["OCC-001"], unresolvedReferenceRefs=[],
                                 applicabilityRuleRef=None),
           reviewState="PENDING")
CTX = dict(occurrences={"OCC-001": dict(text="Write受理時はWrite Pointerを更新する。", version=1)},
           perspectives={"PER-024": 1},
           evidence={"EVID-001": dict(occurrenceId="OCC-001", quote="Write Pointerを更新する")})


def dec(**nd):
    d = deepcopy(DEC)
    d["negativeDecision"].update(nd)
    return d


class DecisionIssueTest(unittest.TestCase):
    def test_valid_local_decision(self):
        self.assertEqual(decision_issues(DEC, CTX), [])

    def test_rejects_missing_reason_evidence_scope(self):
        self.assertEqual(decision_issues(dec(reason=" "), CTX), ["empty_reason"])
        self.assertIn("no_evidence", decision_issues(dec(evidenceRefs=[]), CTX))
        self.assertIn("empty_search_scope", decision_issues(dec(searchedOccurrenceRefs=[]), CTX))
        self.assertEqual(decision_issues({}, CTX), ["invalid_schema"])

    def test_stale_perspective_and_bad_quote(self):
        ctx = deepcopy(CTX)
        ctx["perspectives"]["PER-024"] = 2
        self.assertEqual(decision_issues(DEC, ctx), ["perspective_revision_mismatch"])
        ctx = deepcopy(CTX)
        ctx["evidence"]["EVID-001"]["quote"] = "Reset時にクリア"
        self.assertEqual(decision_issues(DEC, ctx), ["quote_not_in_source"])

    def test_ai_cannot_set_review_state(self):
        self.assertEqual(decision_issues(dict(DEC, reviewState="APPROVED"), CTX), ["review_state_set_by_ai"])

    def test_ip_wide_needs_resolved_references(self):
        self.assertEqual(decision_issues(dec(scope="IP_WIDE", unresolvedReferenceRefs=["REF-1"]), CTX),
                         ["ip_wide_with_unresolved"])
        local = dec(unresolvedReferenceRefs=["REF-1"])
        self.assertEqual(decision_issues(local, CTX), [])
        self.assertIn("INSUFFICIENT_CONTEXT", decision_diagnostics(local))

    def test_unanalyzable_and_blank_cell_not_negative(self):
        ctx = deepcopy(CTX)
        ctx["occurrences"]["OCC-001"]["unanalyzable"] = True
        self.assertEqual(decision_issues(DEC, ctx), ["source_unanalyzable"])
        ctx = deepcopy(CTX)
        ctx["occurrences"]["OCC-001"]["blankCell"] = True
        self.assertEqual(decision_issues(DEC, ctx), ["blank_cell_legend_unresolved"])
        ctx["occurrences"]["OCC-001"]["legendResolved"] = True
        self.assertEqual(decision_issues(DEC, ctx), [])

    def test_other_and_definition_require_review(self):
        self.assertIn("REVIEW_REQUIRED_REASON", decision_diagnostics(dec(reasonCode="DEFINITION_ONLY")))


SYNC = {"fifo.clockMode": dict(value="sync", approved=True)}
RULE = {"RULE-FIFO-08": dict(perspectiveId="PER-024", perspectiveRevision=1,
                             appliesWhen=dict(op="eq", fact="fifo.clockMode", value="async"))}


def na(rule="RULE-FIFO-08"):
    d = dec(applicabilityRuleRef=rule)
    d["disposition"] = "NOT_APPLICABLE"
    return d


class ApplicabilityTest(unittest.TestCase):
    def test_sync_clock_makes_async_perspective_not_applicable(self):
        self.assertEqual(applicability_issues(na(), RULE, SYNC), [])

    def test_unknown_and_candidate_facts_do_not_confirm(self):
        self.assertEqual(applicability_issues(na(), RULE, {}), ["applicability_unknown"])
        cand = {"fifo.clockMode": dict(value="sync", approved=False)}
        self.assertEqual(applicability_issues(na(), RULE, cand), ["applicability_unknown"])

    def test_conflict_and_true(self):
        two = {"fifo.clockMode": [dict(value="sync", approved=True), dict(value="async", approved=True)]}
        self.assertEqual(applicability_issues(na(), RULE, two), ["applicability_conflict"])
        asy = {"fifo.clockMode": dict(value="async", approved=True)}
        self.assertEqual(applicability_issues(na(), RULE, asy), ["applicability_true"])

    def test_rule_missing_or_other_perspective(self):
        self.assertEqual(applicability_issues(na("X"), RULE, SYNC), ["unknown_applicability_rule"])
        rules = {"RULE-FIFO-08": dict(RULE["RULE-FIFO-08"], perspectiveRevision=2)}
        self.assertEqual(applicability_issues(na(), rules, SYNC), ["rule_perspective_mismatch"])

    def test_missing_rule_is_decision_issue(self):
        d = dec()
        d["disposition"] = "NOT_APPLICABLE"
        self.assertEqual(decision_issues(d, CTX), ["missing_applicability_rule"])

    def test_condition_logic_and_no_code_execution(self):
        t, f = dict(op="eq", fact="a", value=1), dict(op="eq", fact="b", value=1)
        facts = {"a": dict(value=1, approved=True), "b": dict(value=2, approved=True)}
        self.assertEqual(evaluate_condition(dict(op="and", args=[t, f]), facts), "FALSE")
        self.assertEqual(evaluate_condition(dict(op="or", args=[t, f]), facts), "TRUE")
        self.assertEqual(evaluate_condition(dict(op="not", arg=f), facts), "TRUE")
        self.assertEqual(evaluate_condition(dict(op="and", args=[t, dict(op="eq", fact="z", value=1)]), facts), "UNKNOWN")
        with self.assertRaises(ValueError):
            evaluate_condition(dict(op="eval", code="1"), facts)


class SearchTest(unittest.TestCase):
    TRACE = dict(deliveredBy="harness", targetSet=["A", "B"], fetched=["A", "B"], unfetched=[], truncated=False,
                 topK=None)

    def test_complete_vs_incomplete(self):
        self.assertEqual(search_outcome(self.TRACE, 0), "NOT_FOUND")
        for change in (dict(unfetched=["B"]), dict(truncated=True), dict(topK=5), dict(deliveredBy="self_report"),
                       dict(fetched=["A"])):
            self.assertEqual(search_trace_status(dict(self.TRACE, **change)), "SEARCH_INCOMPLETE", change)
        self.assertEqual(search_outcome(dict(self.TRACE, topK=5), 0), "NOT_FOUND_SEARCH_INCOMPLETE")
        self.assertEqual(search_outcome(self.TRACE, 2), "FOUND")


class ReviewTest(unittest.TestCase):
    def test_packet_hides_first_judgement(self):
        packet = review_packet(DEC, "OCC", "PER", "APP", "CTX")
        self.assertFalse({"disposition", "negativeDecision", "reason", "reasonCode"} & set(packet))

    def test_compare(self):
        self.assertEqual(compare_review(DEC, dict(found=True, evidenceRefs=["E"])), "REQUIREMENT_FOUND")
        self.assertEqual(compare_review(DEC, dict(found=False, evidenceRefs=[])), "EVIDENCE_INSUFFICIENT")
        self.assertEqual(compare_review(DEC, dict(found=False, evidenceRefs=["E"])), "AGREE")

    def test_transitions_and_authority(self):
        e = dict(obligationId="OBL-1", state="REVIEW_PENDING")
        with self.assertRaises(ValueError):
            transition(e, "APPROVED", actor_kind="ai")
        approved = transition(e, "APPROVED", actor_kind="human")
        with self.assertRaises(ValueError):
            transition(approved, "VALIDATED")
        reopened, candidate = rediscover_requirement(approved)
        self.assertEqual(reopened["state"], "REOPENED")
        self.assertEqual(len(reopened["history"]), 2)
        self.assertEqual(candidate["supersedes"], reopened["history"])

    def test_stale(self):
        cur = dict(occurrenceVersion=1, perspectiveRevision=1, profileDigest="p", referenceDigest="r")
        d = dict(basis=dict(cur))
        self.assertFalse(is_stale(d, cur))
        for k in cur:
            self.assertTrue(is_stale(d, dict(cur, **{k: "changed"})))


class CoverageTest(unittest.TestCase):
    def test_spec_example(self):
        disp = Counter(EXTRACTED=300, NO_REQUIREMENT=500, NOT_APPLICABLE=150, UNCERTAIN=50)
        states = Counter(APPROVED=200, REVIEW_PENDING=450)
        c = coverage(1000, disp, states)
        self.assertEqual(c["returnedRate"], 100.0)
        self.assertEqual(c["negativeApprovalRate"], 30.77)
        self.assertEqual(c["negativeRemaining"], 450)
        self.assertEqual(c["uncertainRemaining"], 50)
        self.assertEqual(c["expected"], 1000)
        self.assertEqual(c["warnings"], ["HIGH_NEGATIVE_RATE"])

    def test_zero_denominator(self):
        c = coverage(0, Counter(), Counter())
        self.assertIsNone(c["returnedRate"])
        self.assertIsNone(c["negativeApprovalRate"])


if __name__ == "__main__":
    unittest.main()
