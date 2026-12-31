from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import extraction_perspectives as E
from extraction_review import BLIND_FORBIDDEN, SOURCE_UNDEFINED
from negative_decision import (NEGATIVE, ND_REQUIRED, OPEN_STATES, REASONS, REQUIRED, SCOPES, STATES,
                               applicability_issues, compare_review, coverage, decision_diagnostics, decision_issues,
                               evaluate_condition, is_stale, missing_description_status, open_state_result,
                               rediscover_requirement, review_packet, search_outcome, search_trace_status,
                               to_obligation_result, transition)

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
        for trace in (dict(self.TRACE, targetSet=[], fetched=[]),
                      {k: v for k, v in self.TRACE.items() if k != "truncated"},
                      dict(self.TRACE, targetSet=[None]), dict(self.TRACE, truncated=None)):
            self.assertEqual(search_trace_status(trace), "SEARCH_INCOMPLETE")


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


TRACE_OK = dict(deliveredBy="harness", targetSet=["A", "B"], fetched=["A", "B"], unfetched=[], truncated=False,
                topK=None)
DONE = dict(relatedChaptersChecked=True, externalReferencesChecked=True, unresolvedExternalRefs=[])


class UndefinedCandidateTest(unittest.TestCase):
    def test_async_fifo_without_gray_becomes_undefined_candidate(self):
        asy = {"fifo.clockMode": dict(value="async", approved=True)}
        applies = evaluate_condition(RULE["RULE-FIFO-08"]["appliesWhen"], asy)
        self.assertEqual(applies, "TRUE")
        self.assertEqual(missing_description_status(TRACE_OK, 0, DONE, applies), "UNDEFINED_CANDIDATE")

    def test_sync_fifo_is_only_a_not_applicable_candidate(self):
        applies = evaluate_condition(RULE["RULE-FIFO-08"]["appliesWhen"], SYNC)
        self.assertEqual(missing_description_status(TRACE_OK, 0, DONE, applies), "NOT_APPLICABLE_CANDIDATE")

    def test_unknown_clock_domain_is_insufficient_context(self):
        applies = evaluate_condition(RULE["RULE-FIFO-08"]["appliesWhen"], {})
        self.assertEqual(missing_description_status(TRACE_OK, 0, DONE, applies), "INSUFFICIENT_CONTEXT")

    def test_csr_priority_not_found_stays_open_until_followup(self):
        # W1C vs HW set priority not found: NOT_FOUND until related chapters and external references are checked
        self.assertEqual(missing_description_status(TRACE_OK, 0, dict(DONE, relatedChaptersChecked=False)), "NOT_FOUND")
        self.assertEqual(missing_description_status(TRACE_OK, 0, dict(DONE, externalReferencesChecked=False)), "NOT_FOUND")
        self.assertEqual(missing_description_status(TRACE_OK, 0, {}), "NOT_FOUND")
        self.assertEqual(missing_description_status(TRACE_OK, 0, DONE), "UNDEFINED_CANDIDATE")

    def test_unresolved_external_reference_blocks_candidate(self):
        followup = dict(DONE, unresolvedExternalRefs=["EXT-1"])
        self.assertEqual(missing_description_status(TRACE_OK, 0, followup), "INSUFFICIENT_CONTEXT")

    def test_incomplete_search_and_found_never_become_candidates(self):
        self.assertEqual(missing_description_status(dict(TRACE_OK, topK=5), 0, DONE), "NOT_FOUND_SEARCH_INCOMPLETE")
        self.assertEqual(missing_description_status(TRACE_OK, 3, DONE), "FOUND")

    def test_open_states_stay_uncertain_not_negative(self):
        row = open_state_result(("S", "OCC-001", "PER-017", 1), "UNDEFINED_CANDIDATE", "W1C/HW set priority", ["EXT-1"])
        self.assertEqual(row["disposition"], "UNCERTAIN")
        with self.assertRaises(ValueError):
            open_state_result(("S", "OCC-001", "PER-017", 1), "NO_REQUIREMENT", "x")


class ExistingContractTest(unittest.TestCase):
    def setUp(self):
        self.library = E.common_library()
        self.occ = [dict(occurrenceId="OCC-001", role="PRIMARY")]
        self.ctx = deepcopy(CTX)
        self.ctx["evidence"]["EVID-001"]["locatorRef"] = "LOC-1"
        self.pid = "PER-024"

    def test_no_requirement_row_matches_extraction_contract(self):
        row = to_obligation_result(DEC, self.ctx, "S")
        self.assertEqual(E._result_errors(row, CTX["occurrences"]["OCC-001"]["text"]), [])
        self.assertEqual(row["disposition"], "NO_REQUIREMENT")
        self.assertEqual(row["reviewState"], "PENDING")

    def test_not_applicable_row_carries_scope_and_reason(self):
        row = to_obligation_result(na(), self.ctx, "S")
        self.assertEqual(E._result_errors(row, CTX["occurrences"]["OCC-001"]["text"]), [])
        row.pop("applicableScope")
        self.assertIn("not_applicable_scope_or_basis_invalid", E._result_errors(row, None))

    def test_missing_locator_is_rejected_by_existing_check(self):
        row = to_obligation_result(DEC, CTX, "S")
        self.assertIn("evidence_incomplete", E._result_errors(row, None))

    def test_open_state_row_is_valid_uncertain(self):
        row = open_state_result(("S", "OCC-001", "PER-024", 1), "NOT_FOUND", "no priority text")
        self.assertEqual(E._result_errors(row, None), [])

    def test_review_state_follows_harness_decision_only(self):
        self.assertEqual(to_obligation_result(DEC, self.ctx, "S", "APPROVED")["reviewState"], "APPROVED")
        self.assertEqual(to_obligation_result(DEC, self.ctx, "S", "REVIEW_PENDING")["reviewState"], "PENDING")

    def test_blind_packet_respects_blind_forbidden_inputs(self):
        packet = review_packet(DEC, "OCC", "PER", "APP", "CTX")
        self.assertFalse(set(BLIND_FORBIDDEN) & set(packet))

    def test_dispositions_are_existing_vocabulary(self):
        self.assertTrue(set(NEGATIVE) <= set(E.DISPOSITIONS))
        self.assertIn("UNDEFINED_CANDIDATE", SOURCE_UNDEFINED)

    def test_schema_matches_module_vocabulary(self):
        schema = json.loads((ROOT / "contracts" / "schemas" / "negative-decision-candidate.schema.json")
                            .read_text(encoding="utf-8"))
        nd = schema["properties"]["negativeDecision"]["properties"]
        self.assertEqual(set(nd["reasonCode"]["enum"]), REASONS)
        self.assertEqual(set(nd["scope"]["enum"]), set(SCOPES))
        self.assertEqual(set(schema["properties"]["disposition"]["enum"]), set(NEGATIVE))
        self.assertEqual(set(schema["$defs"]["reviewLifecycle"]["enum"]), STATES)
        self.assertEqual(set(schema["$defs"]["searchState"]["enum"]), OPEN_STATES)
        self.assertEqual(set(schema["required"]), set(REQUIRED))
        self.assertEqual(set(schema["properties"]["negativeDecision"]["required"]), set(ND_REQUIRED))

    def test_coverage_keeps_expected_denominator_with_existing_counts(self):
        rows = [to_obligation_result(DEC, self.ctx, "S"), to_obligation_result(na(), self.ctx, "S")]
        c = coverage(10, Counter(r["disposition"] for r in rows), Counter(r["reviewState"] for r in rows))
        self.assertEqual(c["expected"], 10)
        self.assertEqual(c["negativeCount"], 2)


class ScaleTest(unittest.TestCase):
    def test_benchmark_runs_consistently_at_smallest_size(self):
        done = subprocess.run([sys.executable, str(ROOT / "tests" / "benchmark_negative_decision.py"), "--pages", "20"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(out["negativeCount"], 100)
        self.assertEqual(out["accepted"] + out["invalid"], 100)
        self.assertEqual(out["reviewObligations"], out["accepted"])
        self.assertTrue(out["consistent"])


if __name__ == "__main__":
    unittest.main()
