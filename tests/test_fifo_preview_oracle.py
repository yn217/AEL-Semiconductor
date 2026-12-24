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


def spec_model(rst, occ, wr, rd, depth=8):
    """Independent restatement of docs/33 FIFO rules (REQ-FIFO-005/007), not read from the oracle."""
    if not rst:
        return dict(wr_accept=0, rd_accept=0, post_occupancy=0, post_rd_valid=0)
    rd_ok = int(rd and occ > 0)
    wr_ok = int(wr and (occ < depth or rd_ok))
    if occ == depth and rd_ok:
        wr_ok = 0  # docs/33: full simultaneous read/write accepts read only
    return dict(wr_accept=wr_ok, rd_accept=rd_ok, post_occupancy=occ + wr_ok - rd_ok, post_rd_valid=rd_ok)


class FifoDecisionCountsAndTypes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = json.loads((ROOT / 'examples/sync_fifo/analysis/decision-table-preview.json').read_text(encoding='utf8'))
        cls.oracle = json.loads((ROOT / 'tests/contracts/fifo-decision-oracle.json').read_text(encoding='utf8'))

    def test_row_counts_24_and_12(self):
        rows = self.oracle['rows']
        self.assertEqual(len(rows), 24)
        self.assertEqual(len({r['id'] for r in rows}), 24)
        self.assertEqual(len({tuple(sorted(r['input'].items())) for r in rows}), 24)
        self.assertEqual(sum(r['input']['rst_n'] == 1 for r in rows), 12)
        self.assertEqual(sum(r['input']['rst_n'] == 0 for r in rows), 12)
        self.assertEqual({r['input']['pre_occupancy'] for r in rows}, {0, 4, 8})

    def test_oracle_equals_independent_spec_model(self):
        for r in self.oracle['rows']:
            i = r['input']
            with self.subTest(row=r['id']):
                self.assertEqual(r['expected'], spec_model(i['rst_n'], i['pre_occupancy'], i['wr_en'], i['rd_en']))

    def test_reset_rows_ignore_pre_occupancy(self):
        for r in self.oracle['rows']:
            if r['input']['rst_n'] == 0:
                self.assertEqual(set(r['expected'].values()), {0})

    def test_cell_kinds_and_types_not_confused(self):
        preview = DecisionTablePreview(self.table, verified_rule_ids=[r['id'] for r in self.table['rules']])
        page = preview.page(0, 100)
        self.assertEqual(len(page['rows']), 24)
        self.assertIsNone(page['next'])
        for row in page['rows']:
            self.assertEqual(len(row['cells']), 4)
            for cell in row['cells']:
                self.assertEqual(cell['specificationState'], 'defined')
                self.assertEqual(cell['unverifiedRuleIds'], [])
                (value,) = cell['expectationCandidates']
                # Hold, dont_care, undefined, unknown, X/Z and N/A must not appear in the FIFO fixture.
                self.assertIn(value['kind'], ('literal', 'expression'))
                if value['kind'] == 'literal':
                    self.assertEqual(value['value']['type'], 'integer')
                    self.assertIn(value['value']['value'], ('0', '1', '7', '8', '3', '4', '5'))
                else:
                    self.assertEqual(cell['outputId'], 'post_occupancy')

    def test_unverified_rules_do_not_become_defined(self):
        page = DecisionTablePreview(self.table).page(0, 100)
        for row in page['rows']:
            for cell in row['cells']:
                self.assertNotEqual(cell['specificationState'], 'defined')
                self.assertTrue(cell['unverifiedRuleIds'])

    def test_mutated_oracle_value_is_detected(self):
        row = dict(self.oracle['rows'][0]['expected'])
        row['wr_accept'] = 1
        i = self.oracle['rows'][0]['input']
        self.assertNotEqual(row, spec_model(i['rst_n'], i['pre_occupancy'], i['wr_en'], i['rd_en']))


if __name__ == '__main__':
    unittest.main()
