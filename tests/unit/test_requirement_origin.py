from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from requirement_origin import (FINDING_KINDS, ORIGINS, PUBLICATION_STATES, RESOLUTION, REVIEW_STATES, SOLVER_STATUS,
                                advance, analysis_label, candidate_issues, change_origin, derivation_state,
                                filter_candidates, finding_issues, stale_ids, transition_issues, use_issues)

SCOPE = dict(ip="FIFO", profile="default", revisionId="REV-A")
EV = dict(occurrenceId="OCC-1", locatorRef="LOC-1", quote="Fullでない場合にWrite要求を受理する。", revisionId="REV-A")


def cand(cid, origin, **kw):
    base = dict(candidateId=cid, origin=origin, scope=SCOPE, reviewState="APPROVED", publicationState="PUBLISHED",
                sourceEvidence=[EV])
    return dict(base, **kw)


def derived(status="UNSAT", premise="SAT", premises=("P1", "P2")):
    return cand("D1", "DERIVED", premises=list(premises), reviewState="PENDING", publicationState="DRAFT",
                derivation=dict(expression="reset -> !(w && r)", method="SMT", status=status,
                                premiseStatus=premise, assumptionRefs=[]))


REQS = {"P1": cand("P1", "EXPLICIT"), "P2": cand("P2", "EXPLICIT")}


def finding(**kw):
    return dict(dict(findingId="F1", kind="GAP_CANDIDATE", question="Full時のRead/Write同時要求", sourceEvidence=[EV],
                     searchedScopes=[], unresolvedReferences=[], alternativeInterpretations=[],
                     relatedRequirementRefs=[], resolutionState="SEARCHING"), **kw)


class OriginTest(unittest.TestCase):
    def test_derived_premises_must_share_ip_and_profile(self):
        reqs = deepcopy(REQS)
        reqs['P1']['scope'] = dict(SCOPE, ip='DMA', profile='other')
        self.assertIn('premise_scope_mismatch', candidate_issues(derived(), reqs))
        self.assertIn('premises_invalid', candidate_issues(derived(premises=({'id': 'P1'},)), REQS))

    def test_explicit_requires_quote_revision_location(self):
        self.assertEqual(candidate_issues(cand("E", "EXPLICIT")), [])
        self.assertIn("evidence_missing", candidate_issues(cand("E", "EXPLICIT", sourceEvidence=[])))
        bad = dict(EV)
        del bad["revisionId"]
        self.assertIn("evidence_quote_or_revision_missing", candidate_issues(cand("E", "EXPLICIT", sourceEvidence=[bad])))
        bad = dict(EV, locatorRef="")
        self.assertIn("evidence_locator_missing", candidate_issues(cand("E", "EXPLICIT", sourceEvidence=[bad])))

    def test_converse_is_not_explicit(self):
        src = dict(EV, normalized="write_req & !full -> accept")
        ok = cand("E", "EXPLICIT", sourceEvidence=[src], normalized="write_req & !full -> accept")
        converse = cand("E", "EXPLICIT", sourceEvidence=[src], normalized="full -> !accept")
        self.assertEqual(candidate_issues(ok), [])
        self.assertEqual(candidate_issues(converse), ["not_stated_by_source"])

    def test_pointer_details_stay_unconfirmed_inference(self):
        inferred = cand("I", "INFERRED", reasoning="hold when not accepted")
        self.assertEqual(candidate_issues(inferred), ["alternatives_missing"])
        inferred["alternativeInterpretations"] = ["hold", "undefined"]
        self.assertEqual(candidate_issues(inferred), [])
        inferred["reviewState"] = "APPROVED"
        self.assertEqual(use_issues(inferred, "formal_spec"), ["origin_not_formal"])
        self.assertEqual(change_origin(inferred, "INFERRED"), "INFERRED")
        with self.assertRaisesRegex(ValueError, "origin_is_immutable"):
            change_origin(inferred, "EXPLICIT")

    def test_derived_checks(self):
        self.assertEqual(candidate_issues(derived(), REQS), [])
        self.assertIn("premises_missing", candidate_issues(derived(premises=()), REQS))
        self.assertIn("premise_unresolved", candidate_issues(derived(premises=("P1", "PX")), REQS))
        reqs = deepcopy(REQS)
        reqs["P1"]["reviewState"] = "PENDING"
        self.assertIn("premise_unapproved", candidate_issues(derived(), reqs))
        reqs = deepcopy(REQS)
        reqs["P2"]["scope"] = dict(SCOPE, revisionId="REV-OLD")
        self.assertIn("premise_stale_revision", candidate_issues(derived(), reqs))
        cyc = {"D1": dict(derived(), reviewState="APPROVED"), "P1": dict(REQS["P1"], premises=["D1"]), "P2": REQS["P2"]}
        self.assertIn("premise_cycle", candidate_issues(derived(), cyc))
        self.assertIn("premise_cycle", candidate_issues(derived(premises=("D1",)), {}))

    def test_solver_states_distinguished(self):
        got = {s: derivation_state(derived(status=s)) for s in ("SAT", "UNSAT", "UNKNOWN", "TIMEOUT", "NOT_RUN")}
        self.assertEqual(got, dict(SAT="refuted", UNSAT="proven", UNKNOWN="unresolved", TIMEOUT="unresolved",
                                   NOT_RUN="unresolved"))
        self.assertEqual(derivation_state(derived(premise="UNSAT")), "vacuous")
        self.assertIn("vacuous_proof", candidate_issues(derived(premise="UNSAT"), REQS))
        self.assertEqual(derivation_state(derived(premise="NOT_RUN")), "unresolved")

    def test_use_control(self):
        d = derived(status="NOT_RUN")
        d.update(reviewState="APPROVED", publicationState="PUBLISHED")
        self.assertEqual(use_issues(d, "obligation", REQS), ["derivation_not_proven"])
        d["derivation"]["status"] = "UNSAT"
        self.assertEqual(use_issues(d, "obligation", REQS), [])
        draft = dict(d, reviewState="PENDING", publicationState="DRAFT")
        self.assertEqual(use_issues(draft, "pass_judgement", REQS), ["not_approved"])
        approved_draft = dict(d, publicationState="DRAFT")
        self.assertEqual(use_issues(approved_draft, "pass_judgement", REQS), ["not_published"])
        self.assertEqual(use_issues(d, "pass_judgement", REQS), [])
        self.assertEqual(d["origin"], "DERIVED")

    def test_assumption_not_formal_pass(self):
        a = cand("A", "ASSUMPTION", assumption=dict(setBy="yn217", purpose="p", appliesTo="FIFO", expires="2027-01-01"))
        self.assertEqual(candidate_issues(a), [])
        self.assertEqual(use_issues(a, "pass_judgement"), ["assumption_not_formal"])
        self.assertEqual(use_issues(a, "assumption_analysis"), [])
        self.assertEqual(analysis_label([a, REQS["P1"]]), "ASSUMPTION_CONDITIONAL")
        self.assertEqual(analysis_label([REQS["P1"]]), "FORMAL")

    def test_external_standard_needs_adoption(self):
        x = cand("X", "EXTERNAL", external=dict(standard="AXI", version="A", clause="A3.1"))
        self.assertEqual(candidate_issues(x), ["external_adoption_unconfirmed"])
        self.assertEqual(use_issues(x, "obligation"), ["invalid_candidate", "external_adoption_unconfirmed"])
        x["external"]["adoptedProfile"] = "default"
        self.assertEqual(use_issues(x, "obligation"), [])

    def test_stale_propagation(self):
        x = cand("X", "EXTERNAL", external=dict(standard="AXI", version="A", clause="c", adoptedProfile="p"))
        dep = dict(derived(), premises=["X"])
        cur = dict(revisionId="REV-A", profile="default", standardVersions={"AXI": "B"})
        self.assertEqual(stale_ids([x, dep, REQS["P1"]], cur), ["D1", "X"])
        cur = dict(revisionId="REV-B", profile="default")
        self.assertEqual(stale_ids([REQS["P1"]], cur), ["P1"])
        self.assertEqual(stale_ids([REQS["P1"]], dict(cur, revisionId="REV-A")), [])
        self.assertEqual(use_issues(dict(REQS["P1"], publicationState="STALE"), "formal_spec"), ["stale"])

    def test_filters(self):
        stale = dict(REQS["P1"], candidateId="S", publicationState="STALE")
        items = [REQS["P2"], derived(), cand("I", "INFERRED"), cand("E0", "EXPLICIT", sourceEvidence=[]), stale]
        ids = lambda n: [c["candidateId"] for c in filter_candidates(items, n)]
        self.assertEqual(ids("explicit_only"), ["P2", "E0", "S"])
        self.assertEqual(ids("inferred_only"), ["I"])
        self.assertEqual(ids("evidence_missing"), ["E0"])
        self.assertEqual(ids("unproven"), [])
        self.assertEqual(ids("stale"), ["S"])


class FindingTest(unittest.TestCase):
    def test_finding_schema(self):
        self.assertEqual(finding_issues(finding()), [])
        self.assertIn("unknown_kind", finding_issues(finding(kind="X")))
        self.assertIn("interpretations_missing", finding_issues(finding(kind="AMBIGUOUS")))
        self.assertIn("conflict_evidence_missing", finding_issues(finding(kind="CONFLICT")))
        self.assertIn("question_missing", finding_issues(finding(question="")))

    def test_zero_hits_do_not_confirm_gap(self):
        review = dict(reviewer="yn217", scopesConfirmed=True)
        self.assertEqual(transition_issues(finding(), "CONFIRMED_GAP", review), ["search_scope_missing"])
        f = finding(searchedScopes=["doc/ch3"])
        self.assertEqual(transition_issues(f, "CONFIRMED_GAP"), ["human_review_missing"])
        f["unresolvedReferences"] = ["ch9"]
        self.assertIn("unresolved_references", transition_issues(f, "CONFIRMED_GAP", review))
        f["unresolvedReferences"] = []
        self.assertEqual(transition_issues(f, "CONFIRMED_GAP", review), [])

    def test_found_elsewhere_keeps_history_and_evidence(self):
        other = dict(EV, occurrenceId="OCC-2", locatorRef="LOC-2")
        with self.assertRaisesRegex(ValueError, "found_evidence_missing"):
            advance(finding(), "FOUND_ELSEWHERE")
        out = advance(finding(), "FOUND_ELSEWHERE", found_in=[other])
        self.assertEqual(out["resolutionState"], "FOUND_ELSEWHERE")
        self.assertEqual(len(out["sourceEvidence"]), 2)
        self.assertEqual(out["history"][0]["from"], "SEARCHING")
        self.assertEqual(transition_issues(out, "SEARCHING"), ["transition_not_allowed"])

    def test_invalid_transition(self):
        self.assertEqual(transition_issues(finding(resolutionState="CANDIDATE"), "CONFIRMED_GAP"),
                         ["transition_not_allowed"])
        self.assertEqual(transition_issues(finding(), "BOGUS"), ["invalid_resolution_state"])


class PriorityTest(unittest.TestCase):
    def test_reset_priority_needs_source_text(self):
        base = cand("R", "INFERRED", reasoning="Reset usually wins", alternativeInterpretations=["Write wins", "undefined"])
        self.assertEqual(candidate_issues(base), [])
        for kind in ("CONVENTION", "AI_GUESS"):
            c = dict(base, priority=dict(winner="Reset", loser="Write", basisKind=kind, basis=[EV]))
            self.assertEqual(candidate_issues(c), ["priority_basis_not_source"])
        c = dict(base, priority=dict(winner="Reset", loser="Write", basisKind="SOURCE", basis=[]))
        self.assertEqual(candidate_issues(c), ["priority_evidence_missing"])
        c = dict(base, priority=dict(winner="Reset", loser="", basisKind="SOURCE", basis=[EV]))
        self.assertEqual(candidate_issues(c), ["priority_parties_missing"])
        c = dict(base, priority=dict(winner="Reset", loser="Write", basisKind="SOURCE", basis=[EV]))
        self.assertEqual(candidate_issues(c), [])
        self.assertEqual(use_issues(c, "formal_spec"), ["origin_not_formal"])

    def test_conflict_finding_rejects_unfounded_priority(self):
        other = dict(EV, occurrenceId="OCC-2", locatorRef="LOC-2")
        conflict = finding(kind="CONFLICT", sourceEvidence=[EV, other])
        self.assertEqual(finding_issues(conflict), [])
        bad = dict(conflict, priorityDecision=dict(winner="Reset", loser="Write", basisKind="CONVENTION", basis=[]))
        self.assertEqual(finding_issues(bad), ["priority_basis_not_source"])
        good = dict(conflict, priorityDecision=dict(winner="Reset", loser="Write", basisKind="SOURCE", basis=[EV]))
        self.assertEqual(finding_issues(good), [])


class ApprovalKeepsOriginTest(unittest.TestCase):
    def test_human_approval_does_not_change_origin(self):
        for origin, extra in (("INFERRED", dict(reasoning="r", alternativeInterpretations=["a"])),
                              ("PROPOSED", dict(rationale="r", impact="i", alternatives=["a"]))):
            pending = cand("C", origin, reviewState="PENDING", publicationState="DRAFT", **extra)
            approved = dict(pending, reviewState="APPROVED", publicationState="PUBLISHED")
            self.assertEqual(approved["origin"], origin)
            self.assertEqual(use_issues(approved, "formal_spec"), ["origin_not_formal"])
            self.assertEqual(approved["origin"], origin)
            self.assertEqual(change_origin(approved, origin), origin)
            for other in ("EXPLICIT", "DERIVED"):
                with self.assertRaisesRegex(ValueError, "origin_is_immutable"):
                    change_origin(approved, other)
            self.assertEqual(approved["origin"], origin)

    def test_proof_does_not_rewrite_derived_to_explicit(self):
        d = derived()
        d.update(reviewState="APPROVED", publicationState="PUBLISHED")
        self.assertEqual(derivation_state(d), "proven")
        with self.assertRaisesRegex(ValueError, "origin_is_immutable"):
            change_origin(d, "EXPLICIT")
        self.assertEqual(d["origin"], "DERIVED")


class ContractAndFixtureTest(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[2]
    SCHEMA = ROOT / "contracts" / "schemas" / "requirement-origin-candidate.schema.json"
    FIXTURE = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "requirement-origin-expected.json").read_text(encoding="utf-8"))

    def validator(self):
        from jsonschema import Draft202012Validator
        schema = json.loads(self.SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        return Draft202012Validator(schema), schema

    def test_schema_enums_match_module(self):
        _, schema = self.validator()
        d = schema["$defs"]
        self.assertEqual(set(d["requirementCandidate"]["properties"]["origin"]["enum"]), ORIGINS)
        self.assertEqual(set(d["finding"]["properties"]["kind"]["enum"]), FINDING_KINDS)
        self.assertEqual(set(d["requirementCandidate"]["properties"]["reviewState"]["enum"]), REVIEW_STATES)
        self.assertEqual(set(d["requirementCandidate"]["properties"]["publicationState"]["enum"]), PUBLICATION_STATES)
        self.assertEqual(set(d["solverStatus"]["enum"]), SOLVER_STATUS)
        self.assertEqual(set(d["finding"]["properties"]["resolutionState"]["enum"]), set(RESOLUTION))
        self.assertFalse(ORIGINS & FINDING_KINDS)

    def test_fixture_records_satisfy_schema_and_expected_issues(self):
        validator, _ = self.validator()
        reqs = self.FIXTURE["requirements"]
        for case in self.FIXTURE["candidates"]:
            with self.subTest(case["name"]):
                self.assertEqual(list(validator.iter_errors(case["record"])), [])
                self.assertEqual(candidate_issues(case["record"], reqs, self.FIXTURE["currentRevision"]),
                                 case["expectIssues"])
                if "expectUseFormalSpec" in case:
                    self.assertEqual(use_issues(case["record"], "formal_spec", reqs, self.FIXTURE["currentRevision"]),
                                     case["expectUseFormalSpec"])
        for case in self.FIXTURE["findings"]:
            with self.subTest(case["name"]):
                self.assertEqual(list(validator.iter_errors(case["record"])), [])
                self.assertEqual(finding_issues(case["record"]), case["expectIssues"])

    def test_schema_rejects_malformed_records(self):
        validator, _ = self.validator()
        good = self.FIXTURE["candidates"][3]["record"]
        self.assertTrue(validator.is_valid(good))
        self.assertFalse(validator.is_valid(dict(good, origin="AMBIGUOUS")))
        self.assertFalse(validator.is_valid(dict(good, reviewState="approved")))
        bad_priority = dict(good, priority=dict(good["priority"], basisKind="HUNCH"))
        self.assertFalse(validator.is_valid(bad_priority))
        self.assertFalse(validator.is_valid({k: v for k, v in good.items() if k != "scope"}))

    def test_no_overlap_with_existing_contracts(self):
        schemas = self.ROOT / "contracts" / "schemas"
        self.assertTrue((schemas / "gap-record.schema.json").is_file())
        text = (self.ROOT / "requirement_origin.py").read_text(encoding="utf-8")
        self.assertNotIn("import gap_", text)
        self.assertNotIn("import reviews", text)
        gap = json.loads((schemas / "gap-record.schema.json").read_text(encoding="utf-8"))
        self.assertFalse(set(FINDING_KINDS) & set(gap["$defs"]["gap"]["properties"]["gapKind"]["enum"]))


if __name__ == "__main__":
    unittest.main()
