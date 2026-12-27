"""Runs tests/contracts/operation-combination-cases.json against the interaction preview.

A pass here shows the preview reproduces the registered candidates' structure. It does not
approve the cases or verify RTL behavior (verificationState stays not_assessed).
"""
from pathlib import Path
import json
import re
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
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


RUN_LOG = ROOT / 'tests/contracts/operation-combination-run-log.json'


def interrupted_preview(data):
    """Synthetic test data (not a spec case): READ is interrupted_by WRITE inside a WRITE interval."""
    case = dict(
        id='SYN-INT-01', title='synthetic interruption', initial='synthetic',
        steps=[dict(id=f'S{i}', edge=i, domainRef='CLK', stimuli={}) for i in range(3)],
        occurrences=[dict(id='A', operationId='WRITE', phaseId='request', stepRef='S0', transactionRef='T1'),
                     dict(id='B', operationId='READ', phaseId='request', stepRef='S1', transactionRef='T2'),
                     dict(id='AE', operationId='WRITE', phaseId='request', stepRef='S2', transactionRef='T1'),
                     dict(id='BE', operationId='READ', phaseId='request', stepRef='S1', transactionRef='T2')],
        relations=[{'kind': 'interrupted_by', 'domainRef': 'CLK', 'from': 'A', 'to': 'B',
                    'fromEnd': 'AE', 'toEnd': 'BE'}],
        resourceRelations=[], expectations=[])
    return dict(data, cases=data['cases'] + [case])


CYCLE_FIELDS = {'pre_occupancy': ('pre', 'occupancy'), 'post_occupancy': ('post', 'occupancy'),
                'wr_accept': ('sample', 'wr_accept'), 'rd_accept': ('sample', 'rd_accept'),
                'post_rd_valid': ('post', 'rd_valid')}


def cycle_mismatches(data, case_id):
    """(edge, field) pairs where the contract's cycle value differs from the preview expectation or stimulus."""
    case = next(c for c in data['cases'] if c['id'] == case_id)
    contract = next(c for c in CONTRACT['cases'] if c['id'] == case_id)
    values = {(e['stepRef'], e['phase'], e['observable']): e['value'] for e in case['expectations']}
    steps = {s['id']: s for s in case['steps']}
    found = []
    for cycle in contract.get('cycles', []):
        step = f"S{cycle['edge']}"
        for field, (phase, observable) in CYCLE_FIELDS.items():
            if values.get((step, phase, observable)) != str(cycle[field]):
                found.append((cycle['edge'], field))
        for field in ('wr_en', 'rd_en', 'rst_n'):
            if steps[step]['stimuli'].get(field) != str(cycle[field]):
                found.append((cycle['edge'], field))
    return found


ARROW_SEQUENCE = re.compile(r'\d+(?:→\d+)+')
PHASE_ORDER = {'pre': 0, 'sample': 1, 'post': 2}


def observed_sequence(data, case_id, observable):
    """Values of one observable in edge order; consecutive repeats collapse to one state."""
    case = next(c for c in data['cases'] if c['id'] == case_id)
    edges = {s['id']: s['edge'] for s in case['steps']}
    rows = sorted((edges[e['stepRef']], PHASE_ORDER[e['phase']], int(e['value']))
                  for e in case['expectations'] if e['observable'] == observable and e['value'].isdigit())
    values = []
    for _, _, value in rows:
        if not values or values[-1] != value:
            values.append(value)
    return values


def contract_sequence(case_id):
    expected = next(c for c in CONTRACT['cases'] if c['id'] == case_id)['expected']
    return [int(v) for v in ARROW_SEQUENCE.search(expected).group(0).split('→')]


def build_run_record():
    """Re-runs the nine cases and four abnormal scenarios against the preview. RTL is not run."""
    model = model_for(ROOT / 'examples/sync_fifo')
    data = json.loads(PREVIEW.read_text(encoding='utf8'))
    cases = []
    for contract in CONTRACT['cases']:
        page = interaction_page(model, case_id=contract['id'])
        case = page['case']
        wanted = {OPERATION[name.split()[0]] for name in contract['operations']}
        ok = ({r['kind'] for r in case['relations']} == {contract['relation']}
              and {o['operationId'] for o in case['occurrences']} == wanted
              and len(case['occurrences']) == OCCURRENCES.get(contract['id'], len(contract['operations'])))
        cases.append(dict(id=contract['id'], relation=contract['relation'], structureReproduced=ok,
                          behaviorVerified=page['behaviorVerified']))
    mutated = json.loads(json.dumps(data))
    next(c for c in mutated['cases'] if c['id'] == 'OPC-FIFO-02')['relations'][0].update(
        kind='same_edge', minOffset=0, maxOffset=0)
    folder, bad = with_preview(mutated)
    with folder:
        try:
            interaction_page(bad, size=5)
            mut03 = False
        except ValueError:
            mut03 = True
    mutated = json.loads(json.dumps(data))
    next(c for c in mutated['cases'] if c['id'] == 'OPC-FIFO-01')['expectations'] = []
    folder, bad = with_preview(mutated)
    with folder:
        mut01 = ('OPC-FIFO-01' in {c['id'] for c in interaction_page(bad, gaps_only=True, size=50)['cases']}
                 and not interaction_page(bad, case_id='OPC-FIFO-01')['behaviorVerified'])
    mutated = json.loads(json.dumps(data))
    first = next(c for c in mutated['cases'] if c['id'] == 'OPC-FIFO-01')['expectations']
    first.append(dict(first[0], id='E-MUT-02', value='0' if first[0]['value'] != '0' else '1'))
    folder, bad = with_preview(mutated)
    with folder:
        diagnostics = {d['code'] for d in interaction_page(bad, case_id='OPC-FIFO-01')['diagnostics']}
        mut02 = 'conflicting_literals' in diagnostics
    window = interaction_page(model, start=0, size=2)
    mut04 = window['total'] == 9 and window['next'] == 2
    muts = [('OPC-MUT-01', mut01), ('OPC-MUT-02', mut02), ('OPC-MUT-03', mut03), ('OPC-MUT-04', mut04)]
    return dict(schemaVersion=1, scope='interaction preview structure only; RTL not executed',
                previewDigest=interaction_page(model, size=1)['previewDigest'],
                rtlExecution='not_run', cases=cases,
                abnormalScenarios=[dict(id=k, detected=v) for k, v in muts])


class OperationCombinationContractTest(unittest.TestCase):
    def test_interrupted_by_is_listed_separately_from_before_and_same_edge(self):
        folder, model = with_preview(interrupted_preview(json.loads(PREVIEW.read_text(encoding='utf8'))))
        with folder:
            kinds = interaction_page(model, matrix=(0, 0, 'same_edge'), size=10)['relationKinds']
            self.assertEqual(sorted(kinds), ['before', 'interrupted_by', 'same_edge'])
            cells = interaction_page(model, matrix=(0, 0, 'interrupted_by'), size=10)['cells']
            self.assertEqual([(c['left'], c['right'], c['count'], c['directed']) for c in cells],
                             [('WRITE', 'READ', 1, True)])
            page = interaction_page(model, pair=('interrupted_by', 'WRITE', 'READ'), size=10)
            self.assertEqual([c['id'] for c in page['cases']], ['SYN-INT-01'])
            self.assertEqual([p['id'] for p in page['cases'][0]['pairs']], ['interrupted_by:WRITE[T1]>READ[T2]'])
            for other in ('before', 'same_edge'):
                self.assertNotIn('SYN-INT-01',
                                 {c['id'] for c in interaction_page(model, pair=(other, 'WRITE', 'READ'), size=100)['cases']})
            self.assertEqual(interaction_page(model, pair=('interrupted_by', 'READ', 'WRITE'), size=10)['total'], 0)

    def test_interrupted_by_with_second_occurrence_outside_the_interval_is_rejected(self):
        data = interrupted_preview(json.loads(PREVIEW.read_text(encoding='utf8')))
        data['cases'][-1]['steps'].append(dict(id='S3', edge=3, domainRef='CLK', stimuli={}))
        data['cases'][-1]['occurrences'][1]['stepRef'] = 'S3'
        data['cases'][-1]['occurrences'][3]['stepRef'] = 'S3'
        folder, model = with_preview(data)
        with folder, self.assertRaises(ValueError):
            interaction_page(model, size=5)

    def test_run_log_matches_a_fresh_run_and_does_not_claim_rtl_execution(self):
        record = build_run_record()
        self.assertEqual(record, json.loads(RUN_LOG.read_text(encoding='utf8')))
        self.assertEqual(len(record['cases']), 9)
        self.assertTrue(all(c['structureReproduced'] and not c['behaviorVerified'] for c in record['cases']))
        self.assertEqual([m['id'] for m in record['abnormalScenarios']], [m['id'] for m in CONTRACT['negativeScenarios']])
        self.assertTrue(all(m['detected'] for m in record['abnormalScenarios']))
        self.assertEqual(record['rtlExecution'], 'not_run')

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

    def test_two_transactions_of_one_operation_stay_distinct_on_the_diagonal(self):
        data = json.loads(PREVIEW.read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-09')
        case['occurrences'][0]['transactionRef'] = 'T1'
        case['occurrences'][1]['transactionRef'] = 'T2'
        folder, model = with_preview(data)
        with folder:
            page = interaction_page(model, pair=('before', 'WRITE', 'WRITE'), size=100)
            selected = next(c for c in page['cases'] if c['id'] == 'OPC-FIFO-09')
            self.assertEqual([p['id'] for p in selected['pairs']], ['before:WRITE[T1]>WRITE[T2]'])
            cells = interaction_page(model, matrix=(0, 0, 'before'), size=10)['cells']
            diagonal = next(c for c in cells if (c['left'], c['right']) == ('WRITE', 'WRITE'))
            self.assertTrue(diagonal['diagonal'])
            self.assertEqual(diagonal['count'], 1)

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
        multi = interaction_page(self.model, multi_ops=['WRITE', 'READ', 'RESET'], size=50)
        self.assertIsNone(multi['coverage']['searchBound'])
        self.assertEqual(multi['coverage']['unexpandedRange'], 'not_enumerated')
        self.assertNotIn('complete', multi['coverage'])

    def test_fifo_02_cycle_values_match_the_preview_expectations(self):
        self.assertEqual(cycle_mismatches(self.data, 'OPC-FIFO-02'), [])
        mutated = json.loads(json.dumps(self.data))
        next(e for c in mutated['cases'] if c['id'] == 'OPC-FIFO-02'
             for e in c['expectations'] if e['id'] == 'E0')['value'] = '6'
        self.assertIn((0, 'post_occupancy'), cycle_mismatches(mutated, 'OPC-FIFO-02'))

    def test_contract_arrow_sequences_match_preview_where_pre_state_is_stated(self):
        for case_id in ('OPC-FIFO-01', 'OPC-FIFO-02'):
            with self.subTest(case_id):
                self.assertEqual(observed_sequence(self.data, case_id, 'occupancy'), contract_sequence(case_id))

    @unittest.expectedFailure
    def test_empty_start_occupancy_sequence_0_to_1_is_stated_in_preview(self):
        self.assertEqual(observed_sequence(self.data, 'OPC-FIFO-03', 'occupancy'), contract_sequence('OPC-FIFO-03'))

    @unittest.expectedFailure
    def test_empty_start_occupancy_sequence_0_1_0_is_stated_in_preview(self):
        self.assertEqual(observed_sequence(self.data, 'OPC-FIFO-04', 'occupancy'), contract_sequence('OPC-FIFO-04'))

    @unittest.expectedFailure
    def test_write_pointer_sequence_7_0_1_is_stated_in_preview(self):
        self.assertEqual(observed_sequence(self.data, 'OPC-FIFO-09', 'wr_ptr'), contract_sequence('OPC-FIFO-09'))


if __name__ == '__main__':
    unittest.main()
