"""Compare the actual candidate file to the independent specification oracle.

Rule IDs are trusted only in this test to inspect candidate values. This does
not grant review authority to the preview or change runtime approval state.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from decision_table import DecisionTablePreview


class FifoPreviewOracle(unittest.TestCase):
    def test_actual_candidate_matches_all_reference_rows(self):
        table = json.loads((ROOT / 'examples/sync_fifo/analysis/decision-table-preview.json').read_text(encoding='utf8'))
        oracle = json.loads((ROOT / 'tests/contracts/fifo-decision-oracle.json').read_text(encoding='utf8'))
        preview = DecisionTablePreview(table, verified_rule_ids=[r['id'] for r in table['rules']])
        self.assertEqual(preview.total, len(oracle['rows']))
        for row in oracle['rows']:
            inputs = row['input']
            selection = dict(rst=str(inputs['rst_n']), wr=str(inputs['wr_en']), rd=str(inputs['rd_en']),
                             occ={0: 'empty', 4: 'middle', 8: 'full'}[inputs['pre_occupancy']])
            with self.subTest(row=row['id']):
                page = preview.page(0, 2, selection)
                self.assertEqual(len(page['rows']), 1)
                cells = page['rows'][0]['cells']
                actual = {}
                for cell in cells:
                    self.assertEqual(cell['specificationState'], 'defined')
                    self.assertEqual(len(cell['expectationCandidates']), 1)
                    value = cell['expectationCandidates'][0]
                    if value['kind'] == 'expression':
                        self.assertEqual(cell['outputId'], 'post_occupancy')
                        # Interpret only the three expressions used by this fixture.
                        pre = inputs['pre_occupancy']
                        expressions = {'pre': pre, 'pre-1': pre - 1, 'pre+1': pre + 1}
                        actual[cell['outputId']] = expressions[value['text']]
                    else:
                        self.assertEqual(value['kind'], 'literal')
                        actual[cell['outputId']] = int(value['value']['value'])
                self.assertEqual(actual, row['expected'])

    def test_runtime_does_not_trust_candidate_rules(self):
        table = json.loads((ROOT / 'examples/sync_fifo/analysis/decision-table-preview.json').read_text(encoding='utf8'))
        row = DecisionTablePreview(table).page(0, 1)['rows'][0]
        self.assertTrue(all(c['specificationState'] in ('needs_review', 'unknown') for c in row['cells']))


if __name__ == '__main__':
    unittest.main()
