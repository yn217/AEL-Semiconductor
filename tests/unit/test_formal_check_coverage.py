from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from formal_check_coverage import summarize


def results(**counts):
    out = []
    for status, n in counts.items():
        out += [dict(obligationId=f'{status}-{i}', status=status, scope='bounded') for i in range(n)]
    return out


class CoverageTests(unittest.TestCase):
    def test_spec_example_1000_obligations(self):
        res = results(sat=300, unsat=500, unknown=60, timeout=40)
        expected = [r['obligationId'] for r in res] + [f'nr-{i}' for i in range(100)]
        s = summarize(expected, res)
        self.assertEqual((s['expected'], s['executed'], s['notRun']), (1000, 900, 100))
        self.assertEqual((s['sat'], s['unsat'], s['unknown'], s['timeout']), (300, 500, 60, 40))
        self.assertAlmostEqual(s['executionRate'], 0.9)
        self.assertAlmostEqual(s['decidedRate'], 0.8)
        self.assertIsNone(s['provedRate'])

    def test_unknown_or_empty_denominator_is_null(self):
        s = summarize(None, results(sat=2))
        self.assertIsNone(s['expected'])
        self.assertIsNone(s['executionRate'])
        self.assertIsNone(s['decidedRate'])
        self.assertIsNone(summarize([], [])['executionRate'])

    def test_axes_are_independent_and_unexpected_reported(self):
        res = [dict(obligationId='A', status='unsat', scope='bounded', modelReview='approved'),
               dict(obligationId='B', status='sat', witnessRechecked=True, reviewState='approved'),
               dict(obligationId='Z', status='sat')]
        s = summarize(['A', 'B', 'C'], res)
        self.assertEqual((s['modelApproved'], s['witnessRechecked'], s['reviewApproved']), (1, 1, 1))
        self.assertEqual(s['unexpectedObligations'], ['Z'])
        self.assertEqual((s['executed'], s['notRun']), (2, 1))

    def test_not_run_and_duplicates(self):
        res = [dict(obligationId='A', status='timeout'), dict(obligationId='A', status='unsat'),
               dict(obligationId='B', status='not_run')]
        s = summarize(['A', 'B'], res)
        self.assertEqual((s['executed'], s['timeout'], s['unsat'], s['notRun']), (1, 0, 1, 1))


if __name__ == '__main__':
    unittest.main()
