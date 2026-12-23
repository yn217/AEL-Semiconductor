import copy
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification_equivalence import (normalize_signature, compare_exact, classify, signature_hash,
                                      run_oracle, validate_oracle_input)


def base():
    return dict(profileId="P1", scopeRef="SCOPE", preconditionRefs=["C1", "C2"],
                stimulusSequence=[dict(id="S0", type="write", value=1), dict(id="S1", type="read", value=0)],
                temporalRelations=[dict(kind="same_edge", **{"from": "S0", "to": "S1"})],
                resourceRelations=[], expectedChecks=[dict(id="E1", stepRef="S1", text="full  is\n1")],
                obligationRefs=["O1"], semanticVersion="1")


class EquivalenceTest(unittest.TestCase):
    def test_ids_do_not_matter(self):
        b = base()
        b["stimulusSequence"][0]["id"], b["stimulusSequence"][1]["id"] = "X", "Y"
        b["temporalRelations"][0].update({"from": "X", "to": "Y"})
        b["expectedChecks"][0].update(id="Z", stepRef="Y")
        self.assertEqual(compare_exact(base(), b)["result"], "exact")

    def test_same_edge_symmetric_but_before_directed(self):
        b = base()
        b["temporalRelations"][0].update({"from": "S1", "to": "S0"})
        self.assertEqual(compare_exact(base(), b)["result"], "exact")
        a = base()
        a["temporalRelations"][0]["kind"] = "before"
        b["temporalRelations"][0]["kind"] = "before"
        r = compare_exact(a, b)
        self.assertEqual((r["result"], r["differingFields"]), ("not_exact", ["temporalRelations"]))

    def test_ordered_arrays_not_sorted(self):
        b = base()
        b["stimulusSequence"].reverse()
        self.assertEqual(compare_exact(base(), b)["result"], "not_exact")
        c = base()
        c["preconditionRefs"].reverse()
        self.assertEqual(compare_exact(base(), c)["differingFields"], ["preconditionRefs"])

    def test_values_profile_version_differ(self):
        for field, value in (("profileId", "P2"), ("semanticVersion", "2"), ("scopeRef", "S2")):
            b = base()
            b[field] = value
            self.assertEqual(compare_exact(base(), b)["differingFields"], [field])
        b = base()
        b["stimulusSequence"][0]["value"] = 2
        self.assertEqual(compare_exact(base(), b)["result"], "not_exact")

    def test_whitespace_only_for_search(self):
        b = base()
        b["expectedChecks"][0]["text"] = "full is 1"
        self.assertEqual(compare_exact(base(), b)["result"], "not_exact")
        x, y = normalize_signature(base()), normalize_signature(b)
        self.assertEqual(x["searchKey"], y["searchKey"])
        self.assertNotEqual(x["digest"], y["digest"])

    def test_missing_or_invalid_is_unknown(self):
        b = base()
        del b["profileId"]
        self.assertEqual(compare_exact(base(), b)["result"], "unknown")
        c = base()
        c["obligationRefs"] = "O1"
        self.assertEqual(normalize_signature(c)["status"], "unknown")
        d = base()
        d["extra"] = 1
        self.assertEqual(normalize_signature(d)["status"], "unknown")
        self.assertEqual(normalize_signature(None)["status"], "unknown")
        e = base()
        e["stimulusSequence"][0]["value"] = float("nan")
        self.assertEqual(normalize_signature(e)["status"], "unknown")

    def test_observation_time_and_range_change_digest(self):
        def with_checks(**kw):
            b = base()
            b["expectedChecks"] = [dict(id="E1", observationRef="full", time="t1", type="eq", value=1)]
            b["expectedChecks"][0].update(kw)
            return b
        ref = normalize_signature(with_checks())["digest"]
        for change in (dict(observationRef="empty"), dict(time="t2"), dict(type="ne"), dict(value=0),
                       dict(quantifier="forall", range=[0, 3])):
            self.assertNotEqual(ref, normalize_signature(with_checks(**change))["digest"], change)
        a, b = with_checks(range=[0, 3]), with_checks(range=[0, 4])
        self.assertEqual(compare_exact(a, b)["differingFields"], ["expectedChecks"])
        b["expectedChecks"][0]["range"] = [0, 3]
        self.assertEqual(compare_exact(a, b)["result"], "exact")

    def test_observation_ref_ids_are_labelled_not_compared_by_name(self):
        a, b = base(), base()
        a["expectedChecks"][0]["observationRef"] = "S1"
        b["stimulusSequence"][1]["id"] = "Q"
        b["temporalRelations"][0]["to"] = "Q"
        b["expectedChecks"][0].update(observationRef="Q", stepRef="Q")
        a["expectedChecks"][0]["stepRef"] = "S1"
        self.assertEqual(compare_exact(a, b)["result"], "exact")

    def test_input_not_mutated(self):
        a = base()
        copy = deepcopy(a)
        normalize_signature(a)
        self.assertEqual(a, copy)


CHK = dict(id='c1', observationRef='full', time='t1', expected='1')


def sig(i, **kw):
    base = dict(id=i, profileId='p', scopeRef='s', preconditionRefs=['A'], stimulusSequence=['push', 'pop'],
                temporalRelations=[['push', 'before', 'pop']], resourceRelations=[], expectedChecks=[CHK],
                obligationRefs=['O1'], semanticVersion='1')
    base.update(kw)
    return base


def res(status, task='T', **kw):
    return dict(taskId=task, status=status, assumptionStatus='consistent', **kw)


class EquivalenceTests(unittest.TestCase):
    def test_exact(self):
        r = classify(sig('L'), sig('R', expectedChecks=[dict(CHK, id='x')]))
        self.assertEqual(r['classification'], 'exact')
        self.assertEqual(signature_hash(sig('L')), signature_hash(sig('R')))

    def test_d01_order_reversed_is_distinct(self):
        r = classify(sig('L'), sig('R', temporalRelations=[['pop', 'before', 'push']]))
        self.assertEqual(r['classification'], 'distinct')
        r = classify(sig('L'), sig('R', stimulusSequence=['pop', 'push']))
        self.assertEqual(r['classification'], 'distinct')

    def test_d02_same_stimulus_different_expectation_not_exact(self):
        r = classify(sig('L'), sig('R', expectedChecks=[dict(CHK, expected='0')]))
        self.assertEqual(r['classification'], 'unknown')
        r = classify(sig('L'), sig('R', expectedChecks=[dict(CHK, id='c9', observationRef='empty')]))
        self.assertEqual(r['classification'], 'distinct')

    def test_missing_expectation_is_partial_overlap(self):
        c2 = dict(id='c2', observationRef='empty', time='t1', expected='0')
        r = classify(sig('L', expectedChecks=[CHK, c2]), sig('R'))
        self.assertEqual(r['classification'], 'partial_overlap')
        self.assertEqual(r['matchedCheckpointPairs'], [['c1', 'c1']])
        self.assertEqual(r['unmatchedLeft'], ['c2'])

    def test_different_time_is_unknown(self):
        r = classify(sig('L'), sig('R', expectedChecks=[dict(CHK, time='t2')]))
        self.assertEqual(r['classification'], 'unknown')

    def test_d03_inclusion_direction(self):
        l, rr = sig('L', preconditionRefs=['A']), sig('R', preconditionRefs=['B'])
        r = classify(l, rr, dict(leftInRight=res('unsat', 'T1'), rightInLeft=res('sat', 'T2')))
        self.assertEqual((r['classification'], r['direction']), ('left_included', 'left_in_right'))
        self.assertEqual(r['solverResultRefs'], ['T1', 'T2'])
        r = classify(l, rr, dict(leftInRight=res('sat'), rightInLeft=res('unsat')))
        self.assertEqual(r['classification'], 'right_included')
        r = classify(l, rr, dict(leftInRight=res('unsat'), rightInLeft=res('unsat')))
        self.assertEqual(r['classification'], 'equivalence_candidate')
        r = classify(l, rr, dict(leftInRight=res('sat'), rightInLeft=res('sat')))
        self.assertEqual(r['classification'], 'unknown')

    def test_unsat_alone_is_not_inclusion_when_checks_differ(self):
        c2 = dict(id='c2', observationRef='empty', time='t1', expected='0')
        r = classify(sig('L', preconditionRefs=['A']), sig('R', preconditionRefs=['B'], expectedChecks=[CHK, c2]),
                     dict(leftInRight=res('unsat'), rightInLeft=res('sat')))
        self.assertEqual(r['classification'], 'partial_overlap')

    def test_d04_profile_differs(self):
        self.assertEqual(classify(sig('L'), sig('R', profileId='q'))['classification'], 'unknown')

    def test_d05_timeout_and_missing_solver_are_unknown(self):
        l, rr = sig('L'), sig('R', preconditionRefs=['B'])
        self.assertEqual(classify(l, rr)['classification'], 'unknown')
        r = classify(l, rr, dict(leftInRight=res('timeout'), rightInLeft=res('unsat')))
        self.assertEqual(r['classification'], 'unknown')

    def test_inconsistent_assumptions_and_snapshot_mismatch_are_unknown(self):
        l, rr = sig('L'), sig('R', preconditionRefs=['B'])
        bad = dict(res('unsat'), assumptionStatus='inconsistent')
        self.assertEqual(classify(l, rr, dict(leftInRight=bad, rightInLeft=res('unsat')))['classification'], 'unknown')
        other = dict(res('unsat'), snapshotId='s2')
        r = classify(l, rr, dict(leftInRight=other, rightInLeft=res('unsat')), snapshot_id='s1')
        self.assertEqual(r['classification'], 'unknown')

    def test_classify_does_not_sort_order_dependent_arrays(self):
        two = dict(preconditionRefs=['A', 'B'])
        rev = dict(preconditionRefs=['B', 'A'])
        self.assertNotEqual(signature_hash(sig('L', **two)), signature_hash(sig('R', **rev)))
        self.assertEqual(classify(sig('L', **two), sig('R', **rev))['classification'], 'unknown')
        c2 = dict(id='c2', observationRef='empty', time='t1', expected='0')
        self.assertNotEqual(signature_hash(sig('L', expectedChecks=[CHK, c2])),
                            signature_hash(sig('R', expectedChecks=[c2, CHK])))
        self.assertNotEqual(signature_hash(sig('L', resourceRelations=['a', 'b'])),
                            signature_hash(sig('R', resourceRelations=['b', 'a'])))
        r = classify(sig('L', obligationRefs=['O1', 'O2']), sig('R', obligationRefs=['O2', 'O1']))
        self.assertEqual(r['classification'], 'unknown')

    def test_precondition_subset_is_not_inclusion_without_solver(self):
        from verification_equivalence import classify_pair
        l, rr = sig('L', preconditionRefs=['A']), sig('R', preconditionRefs=['A', 'B'])
        self.assertEqual(classify_pair(l, rr)['classification'], 'unknown')
        self.assertEqual(classify_pair(rr, l)['classification'], 'unknown')

    def test_check_observation_time_and_type_differences(self):
        for change in (dict(time='t2'), dict(observationRef='x'), dict(type='ne'), dict(range=[0, 1])):
            r = classify(sig('L'), sig('R', expectedChecks=[dict(CHK, **change)]))
            self.assertNotEqual(r['classification'], 'exact', change)
            self.assertNotEqual(signature_hash(sig('L')),
                                signature_hash(sig('R', expectedChecks=[dict(CHK, **change)])))

    def test_reachability_assumption_difference_is_unknown(self):
        r = classify(sig('L'), sig('R', reachabilityAssumptionRefs=['reach1']))
        self.assertEqual(r['classification'], 'unknown')


import verification_equivalence as ve

HUMAN = dict(kind="human", id="reviewer1")


def proposal(**over):
    args = dict(proposal_id="MP1", survivor_id="P1", source_ids=["P2"],
                obligation_map=[dict(sourceId="P2", sourceObligation="O2", survivorExpectation="E1")],
                old_evidence=[dict(sourceId="P2", ref="run-7")],
                impact_links=[dict(ref="REQ-1", kind="requirement")],
                profile_id="prof", semantic_version="1")
    args.update(over)
    return ve.create_merge_proposal(**args)


class MergeTests(unittest.TestCase):
    def test_proposal_holds_required_fields(self):
        p = proposal()
        self.assertEqual(p["survivorId"], "P1")
        self.assertEqual(p["sourceIds"], ["P2"])
        self.assertEqual(p["obligationMap"][0]["survivorExpectation"], "E1")
        self.assertEqual(p["oldEvidence"][0]["ref"], "run-7")
        self.assertEqual(p["impactLinks"][0]["ref"], "REQ-1")
        self.assertEqual(p["unresolved"], [])

    def test_catalog_unchanged_before_approval(self):
        cat = ve.new_catalog(["P1", "P2"])
        before = copy.deepcopy(cat)
        proposal()
        self.assertEqual(cat, before)

    def test_approval_keeps_alias_history_and_no_delete(self):
        cat = ve.new_catalog(["P1", "P2"])
        before = copy.deepcopy(cat)
        new, approved = ve.approve(proposal(), cat, HUMAN, "prof", "1")
        self.assertEqual(cat, before)
        self.assertIn("P2", new["patterns"])
        self.assertEqual(new["patterns"]["P2"]["status"], "superseded")
        self.assertEqual(new["aliases"], {"P2": "P1"})
        self.assertEqual(ve.resolve(new, "P2"), "P1")
        self.assertEqual(new["replacements"][0]["from_"], "P2")
        self.assertEqual(new["history"][0]["sourceIds"], ["P2"])
        self.assertEqual(approved["state"], "approved")

    def test_old_evidence_not_migrated(self):
        new, _ = ve.approve(proposal(), ve.new_catalog(["P1", "P2"]), HUMAN, "prof", "1")
        self.assertEqual(new["legacyEvidence"][0]["ref"], "run-7")
        self.assertFalse(new["legacyEvidence"][0]["migratedToSurvivor"])

    def test_ai_approval_refused(self):
        with self.assertRaises(ValueError):
            ve.approve(proposal(), ve.new_catalog(["P1", "P2"]),
                       dict(kind="ai", id="m"), "prof", "1")

    def test_unmapped_source_is_unresolved_and_blocks_approval(self):
        p = proposal(obligation_map=[])
        self.assertTrue(p["unresolved"])
        with self.assertRaises(ValueError):
            ve.approve(p, ve.new_catalog(["P1", "P2"]), HUMAN, "prof", "1")

    def test_unknown_profile_is_unresolved(self):
        p = proposal(profile_id=None)
        self.assertTrue(p["unresolved"])

    def test_profile_or_version_mismatch_refused(self):
        cat = ve.new_catalog(["P1", "P2"])
        with self.assertRaises(ValueError):
            ve.approve(proposal(), cat, HUMAN, "other", "1")
        with self.assertRaises(ValueError):
            ve.approve(proposal(), cat, HUMAN, "prof", "2")

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            proposal(source_ids=[])
        with self.assertRaises(ValueError):
            proposal(source_ids=["P1"])
        with self.assertRaises(ValueError):
            proposal(source_ids=["P2", "P2"])
        with self.assertRaises(ValueError):
            proposal(old_evidence=[dict(sourceId="X", ref="r")])

    def test_inactive_or_missing_pattern_refused(self):
        with self.assertRaises(ValueError):
            ve.approve(proposal(), ve.new_catalog(["P1"]), HUMAN, "prof", "1")

    def test_double_approval_and_reject(self):
        cat = ve.new_catalog(["P1", "P2"])
        new, approved = ve.approve(proposal(), cat, HUMAN, "prof", "1")
        with self.assertRaises(ValueError):
            ve.approve(approved, new, HUMAN, "prof", "1")
        rejected = ve.reject(proposal(), HUMAN)
        self.assertEqual(rejected["state"], "rejected")
        self.assertEqual(cat["patterns"]["P2"]["status"], "active")

    def test_resolve_unknown(self):
        self.assertIsNone(ve.resolve(ve.new_catalog(["P1"]), "ZZ"))


def oin(events, **kw):
    d = dict(fixtureId="sync_fifo", sourceDigest="d", profileId="default", initialState="reset",
             events=events, assumptions=[], oracleVersion="0")
    d.update(kw)
    return d


def ev(inputs, obs, phase="sample"):
    return dict(domain="clk", edge="rise", phase=phase, inputs=inputs, observedHandshake=obs)


class OracleTest(unittest.TestCase):
    def test_normal_write_then_read(self):
        r = run_oracle(oin([ev(dict(write=True, wdata=7), dict(write_accepted=True, read_accepted=False)),
                            ev(dict(read=True), dict(write_accepted=False, read_accepted=True, rd_data=7))]))
        self.assertEqual(r["status"], "pass")

    def test_dut_false_accept_fails(self):
        r = run_oracle(oin([ev(dict(read=True), dict(write_accepted=False, read_accepted=True, rd_data=0))]))
        self.assertEqual(r["status"], "fail")

    def test_ledger_ignores_observed_acceptance(self):
        r = run_oracle(oin([ev(dict(write=True, wdata=1), dict(write_accepted=False, read_accepted=False)),
                            ev(dict(read=True), dict(write_accepted=False, read_accepted=False, rd_data=1))]))
        self.assertEqual([x["status"] for x in r["results"]], ["fail", "fail"])

    def test_full_rejects_write(self):
        r = run_oracle(oin([ev(dict(write=True, wdata=1), dict(write_accepted=False, read_accepted=False))],
                           initialState=dict(queue=list(range(32)))))
        self.assertEqual(r["status"], "pass")

    def test_simultaneous_full_write_read_uses_pre_state(self):
        r = run_oracle(oin([ev(dict(write=True, read=True, wdata=1),
                               dict(write_accepted=False, read_accepted=True, rd_data=0))],
                           initialState=dict(queue=list(range(32)))))
        self.assertEqual(r["status"], "pass")

    def test_unobserved_is_unknown_not_pass(self):
        r = run_oracle(oin([ev(dict(write=True, wdata=1), dict(write_accepted=True))]))
        self.assertEqual(r["status"], "unknown")

    def test_partial_pass_not_promoted(self):
        r = run_oracle(oin([ev(dict(reset=True), dict(rd_valid=0, rd_data=0, count=0)),
                            ev(dict(write=True, wdata=1), dict(write_accepted=False, read_accepted=False))]))
        self.assertEqual(r["results"][0]["status"], "pass")
        self.assertEqual(r["status"], "fail")

    def test_other_profile_and_ips_unknown(self):
        self.assertEqual(run_oracle(oin([], profileId="x"))["status"], "unknown")
        self.assertEqual(run_oracle(oin([], fixtureId="noc"))["status"], "unknown")
        self.assertEqual(run_oracle(oin([], fixtureId="zzz"))["status"], "unknown")
        self.assertEqual(run_oracle(oin([], initialState="weird"))["status"], "unknown")

    def test_invalid_input(self):
        self.assertTrue(validate_oracle_input(None))
        self.assertTrue(validate_oracle_input(oin([dict(domain="c")])))
        self.assertEqual(run_oracle(oin([]))["status"], "unknown")

    def test_non_boolean_input_is_environment_violation(self):
        r = run_oracle(oin([ev(dict(write="yes"), {})]))
        self.assertTrue(r["results"][0]["environmentViolation"])
        self.assertEqual(r["status"], "unknown")


import pattern_reduction as pr


class PatternReductionTests(unittest.TestCase):
    def test_greedy_rejects_mixed_cost_units(self):
        pats = [dict(id="A", cost=1, costUnit="s", covers=["k"]), dict(id="B", cost=1, costUnit="cycles", covers=["k"])]
        with self.assertRaises(ValueError):
            pr.greedy_reduce(["k"], pats)
        with self.assertRaises(ValueError):
            pr.greedy_reduce(["k"], [dict(id="A", cost=1, costUnit="s", covers=["k"]), dict(id="B", cost=1, covers=[])])
        same = [dict(p, costUnit="s") for p in pats]
        self.assertEqual(pr.greedy_reduce(["k"], same), dict(selected=["A"], remaining=[]))

    def test_merge_proposal_blocks_mixed_cost_units(self):
        pats = [dict(id="OLD", cost=3, costUnit="s", covers=["o"]), dict(id="NEW", cost=2, costUnit="cycles", covers=["o"])]
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], pats, "d")
        self.assertFalse(m["approvable"])
        self.assertIsNone(m["estimatedCostBefore"])
        self.assertTrue(any("costUnit" in d for d in m["diagnostics"]))
        ok = pr.build_merge_proposal("M", ["OLD"], ["NEW"], [dict(p, costUnit="s") for p in pats], "d")
        self.assertEqual((ok["approvable"], ok["costUnit"], ok["estimatedCostAfter"]), (True, "s", 2))

    def test_plan_and_evidence_validity_are_separate(self):
        pats = [dict(id="OLD", cost=1, covers=["o"]), dict(id="NEW", cost=1, covers=["o"])]
        m = pr.build_merge_proposal("M", ["OLD"], ["NEW"], pats, "d")
        self.assertEqual((m["planValidity"], m["executedEvidenceValidity"]), ("plan_only", "not_carried_over"))

    def test_reduction_diff(self):
        pats = [dict(id="A", cost=1, covers=["o1"]), dict(id="B", cost=1, covers=["o2"]),
                dict(id="C", cost=1, covers=[dict(key="o3", basis="approved_equivalence")])]
        d = pr.reduction_diff(["o1", "o2", "o3"], ["A", "B", "C"], ["A"], pats, mandatory=["B"],
                              before_mutation=dict(m="killed"), after_mutation=dict(m="survived"))
        self.assertEqual((d["unsatisfiedBefore"], d["unsatisfiedAfter"]), (["o3"], ["o2", "o3"]))
        self.assertEqual((d["newlyUnsatisfied"], d["mandatoryRemoved"], d["removedPatterns"]),
                         (["o2"], ["B"], ["B", "C"]))
        self.assertEqual(d["detectionRegressions"], ["m"])
        self.assertIsNone(pr.reduction_diff(["o1"], ["A"], ["A"], pats)["detectionRegressions"])

    def test_scope_version_differences(self):
        a = dict(snapshotId="s", profileId="p", scopeDigest="d", signatureVersion="1",
                 assumptionDigest="a", checkerSemanticsVersion="1")
        self.assertEqual(pr.scope_mismatch(a, dict(a, signatureVersion="2")), ["signatureVersion"])
        self.assertEqual(pr.scope_mismatch(a, dict(a, profileId="q")), ["profileId"])

    def test_cas_rolls_back_on_stale_state(self):
        pats = [dict(id="OLD", cost=2, covers=["o"]), dict(id="NEW", cost=1, covers=["o"])]
        state = dict(version=1, patterns=["OLD", "NEW"], aliases={})
        prop = pr.build_merge_proposal("M", ["OLD"], ["NEW"], pats, "d")
        r = pr.apply_merge_proposal(state, prop, pats, 2, "d")
        self.assertFalse(r["applied"])
        self.assertIs(r["state"], state)
        r = pr.apply_merge_proposal(state, prop, pats, 1, "d")
        self.assertEqual(r["state"]["aliases"], {"OLD": "NEW"})


if __name__ == "__main__":
    unittest.main()
