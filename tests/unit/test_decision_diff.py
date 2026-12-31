from itertools import product
from copy import deepcopy
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from decision_diff import changed_cell_examples, difference, overlapping_approval_impact


class DecisionDiffTests(unittest.TestCase):
    def test_new_output_is_visible_even_without_rule_edits(self):
        root = Path(__file__).resolve().parents[2]
        before = json.loads((root / 'examples/sync_fifo/analysis/decision-table-preview.json').read_text(encoding='utf8'))
        after = deepcopy(before)
        after['outputs'].append(dict(id='new_signal'))
        result = changed_cell_examples(before, after, limit=1)
        self.assertTrue(result['examples'])
        self.assertEqual(result['examples'][0]['outputs'][0]['outputId'], 'new_signal')

    def test_changed_cells_show_candidate_values_without_approval(self):
        root = Path(__file__).resolve().parents[2]
        before = json.loads((root / 'examples/sync_fifo/analysis/decision-table-preview.json').read_text(encoding='utf8'))
        after = deepcopy(before)
        rule = next(r for r in after['rules'] if 'wr_accept' in r['expectations']
                    and r['expectations']['wr_accept']['kind'] == 'literal')
        rule['expectations']['wr_accept']['value']['value'] = (
            '1' if rule['expectations']['wr_accept']['value']['value'] == '0' else '0')
        result = changed_cell_examples(before, after)
        self.assertTrue(result['examples'])
        output = next(o for e in result['examples'] for o in e['outputs'] if o['outputId'] == 'wr_accept')
        self.assertNotEqual(output['before'], output['after'])
        self.assertFalse(output['after'][0]['reviewed'])
        self.assertFalse(changed_cell_examples(before, after, scan_limit=0)['complete'])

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
