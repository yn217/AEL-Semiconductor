from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from solver_reachability import run_reachability

DEPTH = 8


def fifo_model():
    # occupancy only (docs/reachability-exclusion-contract.md section 10); data is outside the projection
    clauses = []
    for n in range(DEPTH + 1):
        up = min(n + 1, DEPTH)
        down = max(n - 1, 0)
        cases = [f'(rst_n && wr_en && !rd_en && next_n == {up})',
                 f'(rst_n && rd_en && !wr_en && next_n == {down})',
                 f'(rst_n && wr_en == rd_en && next_n == {n})',
                 '(!rst_n && next_n == 0)']
        clauses.append(f'!(n == {n}) || ' + ' || '.join(cases))  # one clause per pre-state
    return dict(states={'n': dict(type='Int', min=0, max=DEPTH + 1)},
                inputs={k: dict(type='Bool') for k in ('rst_n', 'wr_en', 'rd_en')},
                initial=['n == 0'], transition=clauses, domainRef='clk_main', sourceLayer='spec', assumptionRefs=[])


EXPRS = {'full': f'n == {DEPTH}', 'over': f'n == {DEPTH + 1}'}


def task(ref, bound, **extra):
    return dict(dict(id='FIFO-1', kind='reachability', snapshotId='s', profileId='p', modelDigest='m',
                     assumptions=[], queryExprRef=ref, timeoutMs=20000, resourceLimit=10**7,
                     adapterVersion='a1', transitionModelRef='tm', bound=bound), **extra)


def run(ref, bound, **extra):
    return run_reachability(task(ref, bound, **extra), EXPRS, dict(tm=fifo_model()))


class Ext128Tests(unittest.TestCase):
    def test_resolved_model_and_query_are_bound_to_result(self):
        base = run('full', 7)
        changed = fifo_model()
        changed['initial'] = ['n == 1']
        other = run_reachability(task('full', 7), EXPRS, dict(tm=changed))
        query = run_reachability(task('full', 7), dict(EXPRS, full='n == 0'), dict(tm=fifo_model()))
        self.assertNotEqual(base['inputDigest'], other['inputDigest'])
        self.assertNotEqual(base['inputDigest'], query['inputDigest'])
        self.assertEqual(base['transitionModelRef'], 'tm')
    def test_reachable_with_shortest_witness(self):
        r = run('full', 8)
        self.assertEqual((r['status'], r['exploredDepth']), ('reachable_model', 8))
        self.assertEqual([w['value'] for w in r['witness'] if w['variableId'] == 'n'], list(range(9)))

    def test_bound_too_small_is_bounded_no_witness_not_proof(self):
        r = run('full', 7)
        self.assertEqual((r['status'], r['exploredDepth'], r['bound']), ('bounded_no_witness', 7, 7))
        self.assertFalse(r['closureComplete'])
        self.assertFalse(r['exclusionAllowed'])
        self.assertTrue(any('beyond that bound' in x for x in r['limitations']))

    def test_overflow_state_missed_by_complete_closure_is_scoped_unreachable_not_exclusion(self):
        r = run('over', 10)
        self.assertEqual((r['status'], r['exploredDepth']), ('unreachable_proven_scoped', 8))
        self.assertTrue(r['closureComplete'])
        self.assertIsNone(r['witness'])
        self.assertFalse(r['exclusionAllowed'])
        self.assertFalse(r['independentlyChecked'])
        self.assertTrue(any('scoped to this model' in x for x in r['limitations']))

    def test_unresolved_approved_assumption_blocks_scoped_unreachable(self):
        a = dict(id='A2', exprRef='missing', origin='human', sourceAnchorRefs=['fifo.md#REQ-FIFO-004'],
                 reviewState='approved')
        r = run('over', 10, assumptions=[a])
        self.assertNotEqual(r['status'], 'unreachable_proven_scoped')
        self.assertFalse(r['closureComplete'])

    def test_timeout_is_distinct(self):
        r = run('full', 8, resourceLimit=5)
        self.assertEqual(r['status'], 'timeout')
        self.assertIsNone(r['exploredDepth'])
        self.assertFalse(r['exclusionAllowed'])

    def test_undefined_initial_is_unknown_and_unresolved_ref_is_unknown(self):
        model = fifo_model()
        model['initial'] = []
        r = run_reachability(task('full', 3), EXPRS, dict(tm=model))
        self.assertEqual(r['status'], 'unknown')
        self.assertEqual(run('missing', 3)['status'], 'unknown')

    def test_unapproved_assumption_attributed_and_not_used(self):
        a = dict(id='A1', exprRef='over', origin='ai', sourceAnchorRefs=['fifo.md#REQ-FIFO-004'],
                 reviewState='proposed')
        r = run('full', 8, assumptions=[a])
        self.assertEqual(r['status'], 'reachable_model')
        self.assertEqual(r['assumptions'][0]['sourceAnchorRefs'], ['fifo.md#REQ-FIFO-004'])
        self.assertFalse(r['assumptions'][0]['used'])

    def test_bound_is_attributed_to_source_anchor(self):
        r = run('full', 7, boundSourceAnchorRefs=['fifo.md#REQ-FIFO-004'])
        self.assertEqual((r['status'], r['boundAttribution']), ('bounded_no_witness', 'anchored'))
        self.assertEqual(r['boundSourceAnchorRefs'], ['fifo.md#REQ-FIFO-004'])
        self.assertFalse(any('no source anchor' in x for x in r['limitations']))
        self.assertFalse(r['exclusionAllowed'])

    def test_bound_without_anchor_is_unattributed(self):
        for extra in ({}, dict(boundSourceAnchorRefs=[]), dict(boundSourceAnchorRefs='x'), dict(boundSourceAnchorRefs=[''])):
            r = run('full', 7, **extra)
            self.assertEqual((r['boundAttribution'], r['boundSourceAnchorRefs']), ('unattributed', []))
            self.assertTrue(any('no source anchor' in x for x in r['limitations']))

    def test_unsupported_and_invalid_inputs(self):
        model = fifo_model()
        model['domainRef'] = ['a', 'b']
        self.assertEqual(run_reachability(task('full', 3), EXPRS, dict(tm=model))['status'], 'unsupported')
        self.assertEqual(run_reachability(dict(task('full', 3), kind='gap'), EXPRS, {})['status'], 'error')
        self.assertEqual(run_reachability(task('full', -1), EXPRS, dict(tm=fifo_model()))['status'], 'error')


if __name__ == '__main__':
    unittest.main()

class BoundAttributionTest(unittest.TestCase):
    def test_whitespace_is_not_a_source_anchor(self):
        result = run('full', 0, boundSourceAnchorRefs=[' ', ''])
        self.assertEqual(result['boundAttribution'], 'unattributed')
        self.assertEqual(result['boundSourceAnchorRefs'], [])
        self.assertFalse(result['exclusionAllowed'])
