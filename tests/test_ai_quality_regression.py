from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_quality_regression import (CAUSES, build_run_manifest, check_gold_change,
                                   classify_failure, compare_runs, dump_manifest, pair_fixtures)


class RegressionTests(unittest.TestCase):
    def test_classify(self):
        for c in CAUSES:
            self.assertEqual(classify_failure([c]), c)
        self.assertEqual(classify_failure([]), 'unknown')
        self.assertEqual(classify_failure(['review_error', 'scheduler_loss']), 'unknown')
        self.assertEqual(classify_failure(['bogus']), 'unknown')

    def test_pairing(self):
        r = pair_fixtures([dict(id='F1', kind='fault', controlId='C1'), dict(id='C1', kind='control'),
                           dict(id='F2', kind='fault', controlId='NONE'), dict(id='C2', kind='control')])
        self.assertEqual(r['pairs'], [('F1', 'C1')])
        self.assertEqual(r['unpaired'], ['C2', 'F2'])

    def test_compare_separates_columns(self):
        b = dict(goldDigest='g', cases={'a': dict(passed=False, falsePositives=['x']),
                                        'b': dict(passed=True), 'c': dict(passed=True)})
        a = dict(goldDigest='g', cases={'a': dict(passed=True, falsePositives=['x']),
                                        'b': dict(passed=True, falsePositives=['y']),
                                        'c': dict(passed=False), 'd': dict(passed=True)})
        r = compare_runs(b, a)
        self.assertEqual(r['improvements'], ['a'])
        self.assertEqual(r['newFalsePositives'], {'b': ['y']})
        self.assertEqual(r['regressions'], ['c'])
        self.assertEqual(r['unmatched'], ['d'])

    def test_compare_different_gold_is_incomparable(self):
        self.assertEqual(compare_runs(dict(goldDigest='g1'), dict(goldDigest='g2'))['status'], 'incomparable')
        self.assertEqual(compare_runs({}, {})['status'], 'incomparable')

    def test_gold_change(self):
        old = dict(version='1', digest='d1')
        self.assertEqual(check_gold_change(old, dict(version='1', digest='d2', reason='r'))['status'], 'rejected')
        self.assertEqual(check_gold_change(old, dict(version='2', digest='d2', reason=' '))['status'], 'rejected')
        new = dict(version='2', digest='d2', reason='fix')
        self.assertEqual(check_gold_change(old, new)['status'], 'remeasure_required')
        self.assertEqual(check_gold_change(old, new, ['d2'])['status'], 'accepted')

    def test_manifest_excludes_demo_and_unmeasured(self):
        m = build_run_manifest([dict(id='r1', goldDigest='g', metrics={'p': 1}), dict(id='r2', demo=True, metrics={}),
                                dict(id='r3', source='demo', metrics={}), dict(id='r4')])
        self.assertEqual([r['id'] for r in m['runs']], ['r1'])
        self.assertEqual([e['reason'] for e in m['excluded']], ['demo', 'demo', 'not_measured'])
        self.assertIn('r1', dump_manifest(m))


if __name__ == '__main__':
    unittest.main()
