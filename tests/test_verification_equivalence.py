import copy
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification_equivalence import normalize_signature, compare_exact, classify, signature_hash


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


if __name__ == "__main__":
    unittest.main()
