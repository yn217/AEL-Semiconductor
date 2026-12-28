"""Exercise the persisted candidate-run entry with independent finite signatures and refutations."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pattern_reduction_run import evaluate, load_run, save_run


def fixture():
    scope = dict(snapshotId='s', profileId='p', scopeDigest='d', signatureVersion='1',
                 assumptionDigest='a', checkerSemanticsVersion='1')
    check = dict(observable='count', domain='clk', edge='posedge', phase='post', type='int',
                 expected='count==0', condition='reset', obligationId='O', quantifier='all')
    base = dict(scope=scope, profileId='p', signatureVersion='1', resetAssumption='reset', transactionId='T',
                resourceCoordinate='fifo', terminationCondition='done', executionGuaranteed=True, costUnit='ms')
    patterns = [dict(base, id='A', cost=2, covers=[dict(key='O', basis='exact', sourceRefs=['spec#1'])],
                     stimulusSet=[0, 1], expectedChecks=[check]),
                dict(base, id='B', cost=3, covers=[dict(key='O', basis='exact', evidenceRefs=['old-run'])],
                     stimulusSet=[0], expectedChecks=[dict(check)]),
                dict(base, id='C', cost=4, covers=[dict(key='O', basis='exact', sourceRefs=['spec#1'])], stimulusSet=[0, 1],
                     expectedChecks=[dict(check, expected='count!=1')])]
    return dict(runId='L13', scopeDigest='d', comparisonScope=scope, universe=['O'], patterns=patterns,
                mutation=dict(before={'M': 'killed'}, after={'M': 'killed'}))


class IndependentReductionRun(unittest.TestCase):
    def test_persisted_comparisons_preserve_mapping_and_differences(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = load_run(save_run(evaluate(fixture()), tmp))
        pairs = {(r['left'], r['right']): r['patternComparison'] for r in result['pairwiseRelations']}
        self.assertEqual(pairs['A', 'B']['classification'], 'right_included')
        self.assertEqual(pairs['A', 'C']['checkpointReview'][0]['differingFields'], ['expected'])
        self.assertNotEqual(pairs['A', 'C']['classification'], 'equivalence_candidate')
        self.assertFalse(result['approvable'])
        self.assertEqual(result['proposal']['unmatchedTargets'], ['O'])
        self.assertEqual(result['proposal']['sourceMappings'][0]['evidenceRefs'], ['old-run'])
        self.assertEqual(result['proposal']['planValidity'], 'plan_only')

    def test_matching_checkpoints_allow_only_a_plan_candidate(self):
        job = fixture()
        job['patterns'][2]['expectedChecks'] = deepcopy(job['patterns'][0]['expectedChecks'])
        result = evaluate(job)
        self.assertTrue(result['approvable'])
        pairs = {(r['left'], r['right']): r['patternComparison'] for r in result['pairwiseRelations']}
        self.assertEqual(pairs['A', 'C']['classification'], 'equivalence_candidate')
        self.assertEqual(result['proposal']['executedEvidenceValidity'], 'not_carried_over')
        self.assertEqual(result['proposal']['sourceMappings'][0]['evidenceRefs'], ['old-run'])

    def test_one_sided_checkpoint_blocks_merge(self):
        job = fixture()
        job['patterns'][2].pop('expectedChecks')
        result = evaluate(job)
        self.assertFalse(result['approvable'])
        self.assertEqual(result['proposal']['unmatchedTargets'], ['O'])

    def test_missing_guard_field_blocks_merge(self):
        job = fixture()
        job['patterns'][2].pop('profileId')
        result = evaluate(job)
        self.assertFalse(result['approvable'])
        self.assertTrue(any('profileId is missing' in d for d in result['proposal']['diagnostics']))

    def test_missing_spec_evidence_blocks_merge(self):
        job = fixture()
        job['patterns'][0]['covers'][0].pop('sourceRefs')
        result = evaluate(job)
        self.assertFalse(result['approvable'])
        self.assertEqual(result['proposal']['unmatchedTargets'], ['O'])

    def test_independent_witness_and_unapproved_source_block_reduction(self):
        job = fixture()
        job['refutations'] = [dict(obligation=dict(id='O', scopeDigest='d', variables={'x': [0, 1]},
            expectations={'0': 'zero', '1': 'one'}, requiredCheckpoint=dict(observable='count', phase='post'),
            sourceRefs=['spec#1']), checkpoints=[dict(id='cp', status='approved', observable='count',
                                                       phase='post', assignments=[dict(x=0)])])]
        result = evaluate(job)
        self.assertFalse(result['approvable'])
        self.assertEqual(result['refutations'][0]['witnesses'][0]['assignment'], {'x': 1})
        job = fixture()
        job['patterns'][1]['covers'][0].update(basis='approved_equivalence', approved=False)
        result = evaluate(job)
        self.assertFalse(result['approvable'])
        self.assertEqual(result['proposal']['unmatchedTargets'], ['O'])
        self.assertFalse(result['proposal']['sourceMappings'][0]['valid'])

    def test_unresolved_refutation_and_scope_mismatch_do_not_approve(self):
        job = fixture()
        job['refutations'] = [dict(obligation=dict(id='O', scopeDigest='d', variables={'x': [0, 1]},
            excluded=[dict(x=0), dict(x=1)], expectations={}, requiredCheckpoint=dict(observable='count', phase='post'),
            sourceRefs=['spec#1']))]
        result = evaluate(job)
        self.assertFalse(result['approvable'])
        self.assertIn('refutation unresolved: O', result['gate']['reasons'])
        job['refutations'][0]['obligation']['scopeDigest'] = 'other'
        self.assertEqual(evaluate(job)['status'], 'unknown')
