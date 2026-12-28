from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from wait_cycles import analyze, build_wait_models


def res(i):
    return dict(id=i, kind='resource')


def clause(cid, waiter, alts, src=('s',)):
    return dict(id=cid, waiterRef=waiter, alternatives=alts, sourceRefs=list(src))


class WaitCycleTests(unittest.TestCase):
    def test_two_resource_cycle_is_candidate_only(self):  # contract section 7 synthetic
        r = analyze(dict(nodes=[res('T0'), res('T1')],
                         clauses=[clause('c0', 'T0', [['T1']]), clause('c1', 'T1', [['T0']])]))
        self.assertEqual(r['classification'], 'cycle_candidate')
        f = r['findings'][0]
        self.assertEqual((f['members'], f['status'], f['closed']), (['T0', 'T1'], 'candidate', True))
        self.assertEqual(f['waitClauseRefs'], ['c0', 'c1'])
        self.assertFalse(r['independentlyReviewed'])

    def test_or_alternative_marks_escape_not_closed(self):
        r = analyze(dict(nodes=[res('T0'), res('T1'), res('R2')],
                         clauses=[clause('c0', 'T0', [['T1'], ['R2']]), clause('c1', 'T1', [['T0']]),
                                  clause('c2', 'R2', [[]])]))
        f = r['findings'][0]
        self.assertEqual((f['closed'], f['escapeCandidateClauseRefs']), (False, ['c0']))

    def test_acyclic_complete_is_no_cycle_in_model(self):
        r = analyze(dict(nodes=[res('A'), res('B')], clauses=[clause('c0', 'A', [['B']])]))
        self.assertEqual((r['classification'], r['findings']), ('no_cycle_in_model', []))
        self.assertIn('supplied model', ' '.join(r['limitations']))

    def test_missing_premise_is_not_absence(self):
        r = analyze(dict(nodes=[res('A'), res('B')],
                         clauses=[clause('c0', 'A', [['B']]), clause('c1', 'B', None)]))
        self.assertEqual(r['classification'], 'insufficient_premise')
        self.assertEqual(r['premiseGaps'][0]['reason'], 'alternatives_not_obtained')
        r = analyze(dict(nodes=[res('A')], clauses=[clause('c0', 'A', [['X']])]))
        self.assertEqual(r['classification'], 'insufficient_premise')
        r = analyze(dict(nodes=[res('A'), res('B')], clauses=[clause('c0', 'A', [['B']], src=())]))
        self.assertEqual(r['premiseGaps'][0]['reason'], 'no_source_reference')

    def test_empty_or_and_empty_and_distinguished_from_unknown(self):
        r = analyze(dict(nodes=[res('A')], clauses=[clause('c0', 'A', []), clause('c1', 'A', [[]])]))
        self.assertEqual((r['classification'], r['premiseGaps']), ('no_cycle_in_model', []))

    def test_self_loop_and_unsupported_kind(self):
        r = analyze(dict(nodes=[res('A')], clauses=[clause('c0', 'A', [['A']])]))
        self.assertEqual(r['findings'][0]['members'], ['A'])
        with self.assertRaises(ValueError):
            analyze(dict(nodes=[dict(id='A', kind='bogus')], clauses=[]))

    def test_cycle_with_other_gaps_keeps_gaps(self):
        r = analyze(dict(nodes=[res('A'), res('B')],
                         clauses=[clause('c0', 'A', [['B']]), clause('c1', 'B', [['A']]), clause('c2', 'A', None)]))
        self.assertEqual((r['classification'], len(r['premiseGaps'])), ('cycle_candidate', 1))


class IncompleteCycleTest(unittest.TestCase):
    def test_cycle_with_missing_premise_does_not_claim_closed(self):
        result = analyze(dict(nodes=[res('A'), res('B')],
                              clauses=[clause('a', 'A', [['B']]), clause('b', 'B', [['A']]),
                                       clause('missing', 'A', None)]))
        self.assertEqual(result['classification'], 'cycle_candidate')
        self.assertIsNone(result['findings'][0]['closed'])

    def test_unobtained_nodes_or_clauses_are_insufficient_not_absence(self):
        self.assertEqual(analyze({})['classification'], 'insufficient_premise')
        r = analyze(dict(nodes=[res('A')], clauses=None))
        self.assertEqual((r['classification'], r['premiseGaps'][0]['reason']),
                         ('insufficient_premise', 'clauses_not_obtained'))


class WaitExtractionTests(unittest.TestCase):
    def test_ledger_holders_and_blocked_acquires_form_candidate_cycle(self):
        from sael.core.resource_ownership import ResourceLedger
        r0, r1 = ResourceLedger(['u', 'R0', []], 'exclusive'), ResourceLedger(['u', 'R1', []], 'exclusive')
        self.assertEqual(r0.acquire('T0', event_ref='e0')['status'], 'ok')
        self.assertEqual(r1.acquire('T1', event_ref='e1')['status'], 'ok')
        self.assertEqual(r1.acquire('T0', event_ref='e2')['status'], 'violation')
        self.assertEqual(r0.acquire('T1', event_ref='e3')['status'], 'violation')
        holds = [dict(resourceRef=ledger.resource_key[1], holderRef=owner, sourceRefs=['snap'], profileId='p', vc='vc0')
                 for ledger in (r0, r1) for owner in ledger.snapshot()['holders']]
        blocked = [dict(waiterRef='T0', resourceRef='R1', eventRef='e2', sourceRefs=['s:T0'], profileId='p', vc='vc0'),
                   dict(waiterRef='T1', resourceRef='R0', eventRef='e3', sourceRefs=['s:T1'], profileId='p', vc='vc0')]
        (out,) = build_wait_models([], blocked, holds, 'scope', 'dig')
        self.assertEqual((out['profileId'], out['vc'], out['result']['classification']), ('p', 'vc0', 'cycle_candidate'))
        f = out['result']['findings'][0]
        self.assertEqual((f['members'], f['closed'], f['deadlockStatus']), (['R0', 'R1', 'T0', 'T1'], True, 'unknown'))

    def test_blocked_acquire_without_holder_record_is_premise_gap(self):
        blocked = [dict(waiterRef='T0', resourceRef='R1', eventRef='e2', sourceRefs=['s'], profileId='q', vc='vc0')]
        holds = [dict(resourceRef='R0', holderRef='T1', sourceRefs=['s'], profileId='p', vc='vc0')]
        results = {(o['profileId'], o['vc']): o['result'] for o in build_wait_models([], blocked, holds)}
        self.assertEqual(results[('q', 'vc0')]['classification'], 'insufficient_premise')
        self.assertEqual(results[('q', 'vc0')]['premiseGaps'][0]['reason'], 'alternatives_not_obtained')
        self.assertEqual(results[('p', 'vc0')]['classification'], 'no_cycle_in_model')

    def test_credit_pressure_edge_reversed_to_waiter_forms_channel_cycle(self):
        edges = [dict(kind='credit', **{'from': 'ch_a', 'to': 'ch_b'}, sourceRefs=['bp:1'], profileId='p', vc='vc0'),
                 dict(kind='credit', **{'from': 'ch_b', 'to': 'ch_a'}, sourceRefs=['bp:2'], profileId='p', vc='vc0')]
        (out,) = build_wait_models(edges, [], [])
        self.assertEqual(out['result']['classification'], 'cycle_candidate')
        self.assertEqual(out['result']['findings'][0]['members'], ['ch_a', 'ch_b'])

    def test_cdc_pressure_edge_is_not_inferred_as_wait(self):
        edges = [dict(kind='cdc', **{'from': 'ch_a', 'to': 'ch_b'}, sourceRefs=['bp:3'], profileId='p', vc='vc0')]
        (out,) = build_wait_models(edges, [], [])
        self.assertEqual(out['result']['classification'], 'insufficient_premise')
        self.assertEqual(out['result']['findings'], [])
        self.assertEqual(out['result']['premiseGaps'][0]['reason'], 'alternatives_not_obtained')


if __name__ == '__main__':
    unittest.main()
