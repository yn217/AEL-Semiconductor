from itertools import product
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from decision_diff import difference, overlapping_approval_impact


class DecisionDiffTests(unittest.TestCase):
    def test_changed_rule_overlap_marks_only_relevant_approvals(self):
        def rule(name, values, output='Q'):
            return dict(id=name, selector={'state': values}, expectations={output: {'kind': 'literal'}})
        before = dict(axes=[dict(id='state', partitions=[dict(id=x) for x in ('empty', 'full')])],
                      rules=[rule('EMPTY', ['empty']), rule('FULL', ['full']), rule('OTHER', ['full'], 'Z')])
        after = dict(before, rules=before['rules'] + [rule('CONTRADICTION', ['full'])])
        impact = overlapping_approval_impact(before, after, ['EMPTY', 'FULL', 'OTHER'])
        self.assertEqual(impact, dict(ruleIds=['FULL'], complete=True))
        limited = overlapping_approval_impact(before, after, ['EMPTY', 'FULL', 'OTHER'], max_checks=0)
        self.assertFalse(limited['complete'])
        self.assertIn('FULL', limited['ruleIds'])

    def test_matches_explicit_coordinates(self):
        rng = random.Random(42)
        for _ in range(100):
            left = {str(i): rng.sample(list('abcd'), rng.randint(1, 4)) for i in range(4)}
            right = {str(i): rng.sample(list('abcd'), rng.randint(1, 4)) for i in range(4)}
            if rng.randrange(2):
                right.pop('0')
            def coords(dom):
                return [dict(zip(dom, values)) for values in product(*dom.values())]
            expected = [row for row in coords(left) if row not in coords(right)]
            result = difference(left, right, 7)
            self.assertEqual(result['count'], str(len(expected)))
            self.assertEqual(result['examples'], expected[:7])
            self.assertEqual(result['truncated'], len(expected) > 7)

    def test_skips_large_shared_blocks(self):
        left = {str(i): ['0', '1'] for i in range(80)}
        right = dict(left, **{'0': ['0']})
        result = difference(left, right, 2)
        self.assertEqual(result['count'], str(2 ** 79))
        self.assertEqual(len(result['examples']), 2)
        self.assertEqual(result['examples'][0]['0'], '1')
