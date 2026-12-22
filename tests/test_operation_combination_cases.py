"""Runs tests/contracts/operation-combination-cases.json against the interaction preview.

A pass here shows the preview reproduces the registered candidates' structure. It does not
approve the cases or verify RTL behavior (verificationState stays not_assessed).
"""
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from interaction_cases import validate_interaction
from interaction_preview import interaction_page

CONTRACT = json.loads((ROOT / 'tests/contracts/operation-combination-cases.json').read_text(encoding='utf8'))
PREVIEW = ROOT / 'examples/sync_fifo/analysis/interaction-preview.json'
OPERATION = {'Write': 'WRITE', 'Read': 'READ', 'Reset': 'RESET', 'Repeated': 'WRITE'}
OCCURRENCES = {'OPC-FIFO-06': 4}


def model_for(root):
    return SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})


def with_preview(data):
    folder = TemporaryDirectory()
    (Path(folder.name) / 'analysis').mkdir()
    (Path(folder.name) / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
    return folder, model_for(Path(folder.name).resolve())


class OperationCombinationContractTest(unittest.TestCase):
    def setUp(self):
        self.model = model_for(ROOT / 'examples/sync_fifo')
        self.data = json.loads(PREVIEW.read_text(encoding='utf8'))

    def test_the_nine_contract_cases_are_reproduced_with_relation_and_operations(self):
        self.assertEqual(len(CONTRACT['cases']), 9)
        for contract in CONTRACT['cases']:
            with self.subTest(contract['id']):
                page = interaction_page(self.model, case_id=contract['id'])
                case = page['case']
                self.assertEqual({r['kind'] for r in case['relations']}, {contract['relation']})
                wanted = {OPERATION[name.split()[0]] for name in contract['operations']}
                self.assertEqual({o['operationId'] for o in case['occurrences']}, wanted)
                self.assertEqual(len(case['occurrences']),
                                 OCCURRENCES.get(contract['id'], len(contract['operations'])))
                self.assertEqual(contract['executionState'], 'not_run')
                self.assertFalse(page['behaviorVerified'])

    def test_pair_table_separates_same_edge_direction_diagonal_and_repetition(self):
        ids = lambda **kw: {c['id'] for c in interaction_page(self.model, size=100, **kw)['cases']}
        self.assertEqual(ids(pair=('before', 'READ', 'WRITE')), {'OPC-FIFO-02', 'OPC-FIFO-06'})
        self.assertEqual(ids(pair=('before', 'WRITE', 'READ')), {'OPC-FIFO-04'})
        self.assertEqual(ids(pair=('same_edge', 'WRITE', 'READ')), {'OPC-FIFO-01', 'OPC-FIFO-03', 'OPC-FIFO-05', 'OPC-FIFO-08'})
        self.assertEqual(ids(pair=('before', 'WRITE', 'WRITE')), {'OPC-FIFO-09'})
        cells = interaction_page(self.model, matrix=(0, 0, 'before'), size=10)['cells']
        by = {(c['left'], c['right']): c for c in cells}
        self.assertTrue(by[('WRITE', 'WRITE')]['diagonal'])
        self.assertFalse(by[('READ', 'WRITE')]['diagonal'])
        self.assertTrue(all(c['directed'] for c in cells))
        self.assertNotEqual(by[('READ', 'WRITE')]['count'], by[('WRITE', 'READ')]['count'])
        sym = interaction_page(self.model, matrix=(0, 0, 'same_edge'), size=10)['cells']
        self.assertFalse(any(c['directed'] for c in sym))

    def test_interval_and_interruption_kinds_are_not_registered_for_sync_fifo(self):
        kinds = interaction_page(self.model, matrix=(0, 0, 'same_edge'), size=10)['relationKinds']
        self.assertEqual(sorted(kinds), ['before', 'same_edge'])

    def test_negative_mut_03_same_edge_misedit_is_detected(self):
        case = next(c for c in self.data['cases'] if c['id'] == 'OPC-FIFO-02')
        case['relations'][0].update(kind='same_edge', minOffset=0, maxOffset=0)
        with self.assertRaises(ValueError):
            validate_interaction(case, self.data['operations'])
        folder, model = with_preview(self.data)
        with folder, self.assertRaises(ValueError):
            interaction_page(model, size=5)

    def test_negative_mut_01_removed_expectation_is_reported_as_gap_not_pass(self):
        for case in self.data['cases']:
            if case['id'] == 'OPC-FIFO-01':
                case['expectations'] = []
        folder, model = with_preview(self.data)
        with folder:
            page = interaction_page(model, gaps_only=True, size=50)
            self.assertIn('OPC-FIFO-01', {c['id'] for c in page['cases']})
            self.assertFalse(interaction_page(model, case_id='OPC-FIFO-01')['behaviorVerified'])

    def test_negative_mut_02_conflicting_expectations_are_listed_not_resolved(self):
        case = next(c for c in self.data['cases'] if c['id'] == 'OPC-FIFO-01')
        first = case['expectations'][0]
        other = '0' if first['value'] != '0' else '1'
        case['expectations'].append(dict(first, id='E-MUT-02', value=other))
        folder, model = with_preview(self.data)
        with folder:
            page = interaction_page(model, case_id='OPC-FIFO-01')
        self.assertIn('conflicting_literals', {d['code'] for d in page['diagnostics']})
        kept = next(e for e in page['case']['expectations'] if e['id'] == first['id'])
        self.assertEqual(kept['value'], first['value'])

    def test_negative_mut_04_limited_windows_report_remaining_pages(self):
        page = interaction_page(self.model, start=0, size=2)
        self.assertEqual(page['total'], 9)
        self.assertEqual(page['next'], 2)


if __name__ == '__main__':
    unittest.main()
