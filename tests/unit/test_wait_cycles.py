from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from wait_cycles import analyze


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


if __name__ == '__main__':
    unittest.main()

class IncompleteCycleTest(unittest.TestCase):
    def test_cycle_with_missing_premise_does_not_claim_closed(self):
        result = analyze(dict(nodes=[res('A'), res('B')],
                              clauses=[clause('a', 'A', [['B']]), clause('b', 'B', [['A']]),
                                       clause('missing', 'A', None)]))
        self.assertEqual(result['classification'], 'cycle_candidate')
        self.assertIsNone(result['findings'][0]['closed'])
