from pathlib import Path
import json
import re
import os
from tempfile import TemporaryDirectory
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from interaction_preview import interaction_page, gap_candidates, load_interaction


class InteractionPreviewTest(unittest.TestCase):
    def test_specification_filter_is_independent_of_execution(self):
        import interaction_preview as preview
        def status(model, case):
            selected = case['id'] == 'OPC-FIFO-01'
            return dict(specification=dict(state='gap' if selected else 'stated',
                                           groups=['undefined', 'conflict'] if selected else []),
                        plan=dict(state='unplanned'), execution=dict(state='fail' if selected else 'not_run'))
        with patch.object(preview, 'case_status', side_effect=status):
            for group in ('undefined', 'conflict'):
                page = interaction_page(self.model, specification=group, execution='fail')
                self.assertEqual([c['id'] for c in page['cases']], ['OPC-FIFO-01'])
                self.assertEqual(page['cases'][0]['status']['specificationGroups'], ['undefined', 'conflict'])
                self.assertEqual(interaction_page(self.model, specification=group, execution='pass')['total'], 0)
            with self.assertRaises(ValueError):
                interaction_page(self.model, specification='invalid')

    def setUp(self):
        self.model = SimpleNamespace(root=ROOT / 'examples/sync_fifo', profile='default',
                                     snapshot_id='S', records={})

    def test_pages_identify_project_profile_and_snapshot(self):
        self.model.config = {'projectId': 'PROJECT'}
        page = interaction_page(self.model, matrix=(0, 0, 'same_edge'), size=2)
        self.assertEqual((page['projectId'], page['profileId'], page['snapshotId']),
                         ('PROJECT', 'default', 'S'))

    def test_multi_scope_counts_are_catalog_skeletons_not_registered_cases(self):
        data, _, _, _, indexes = load_interaction(self.model, indexed=True)
        scope = interaction_page(self.model, multi_ops=())['coverage']['catalogSkeletonScope']
        n = len(data['operations'])
        self.assertEqual(scope['operations'], n)
        self.assertEqual([row['count'] for row in scope['enumerated']],
                         [str(n * (n + 1) // 2), str(n * n), str(n * (n + 1) * (n + 2) // 6)])
        self.assertIsNone(scope['notEnumerated'][-1]['count'])
        self.assertEqual(len(indexes.operations), n)

    def test_matrix_counts_match_filtered_pair_lists(self):
        import interaction_preview as preview
        def status(model, case):
            state = {'OPC-FIFO-01': 'fail', 'OPC-FIFO-02': 'stale'}.get(case['id'], 'not_run')
            return dict(execution=dict(state=state), plan=dict(state='unplanned'),
                        specification=dict(state='gap' if case['id'] == 'OPC-FIFO-01' else 'stated'))

        with patch.object(preview, 'case_status', side_effect=status), patch.object(
                preview, 'case_gaps', side_effect=lambda model, case: ['missing_value']
                if case['id'] == 'OPC-FIFO-01' else []):
            for kind in ('same_edge', 'before'):
                for gaps, execution in ((False, 'fail'), (False, 'stale'), (True, 'stale'), (True, 'fail')):
                    matrix = interaction_page(self.model, matrix=(0, 0, kind), size=12,
                                              gaps_only=gaps, execution=execution)
                    for cell in matrix['cells']:
                        page = interaction_page(self.model, pair=(kind, cell['left'], cell['right']),
                                                gaps_only=gaps, execution=execution)
                        self.assertEqual(cell['count'], page['total'])
                    if gaps and execution == 'stale':
                        self.assertEqual(matrix['cells'], [])
                    if not gaps and execution == 'stale' and kind == 'before':
                        self.assertTrue(matrix['cells'])

    def test_matrix_and_gap_pages_reuse_snapshot_indexes(self):
        import interaction_preview as preview
        preview.load_interaction(self.model, indexed=True)
        with patch.object(preview.InteractionIndexes, '__init__', side_effect=AssertionError('index rebuilt')):
            first = interaction_page(self.model, matrix=(0, 0, 'same_edge'), size=2)
            second = interaction_page(self.model, matrix=(2, 0, 'same_edge'), size=2)
            self.assertEqual(first['relationKinds'], second['relationKinds'])
        self.model.snapshot_id = 'gap-index'
        with patch.object(preview, 'case_gaps', wraps=preview.case_gaps) as gaps:
            first = interaction_page(self.model, gaps_only=True, size=1)
            count = gaps.call_count
            second = interaction_page(self.model, gaps_only=True, start=1, size=1)
            pair = interaction_page(self.model, gaps_only=True, pair=('same_edge', 'READ', 'WRITE'))
            self.assertGreater(count, 0)
            self.assertEqual(gaps.call_count, count)
            self.assertEqual(first['total'], second['total'])
            self.assertLessEqual(pair['total'], first['total'])

    def test_multi_operation_cases_count_instances_not_phases(self):
        data = json.loads((self.model.root / 'analysis/interaction-preview.json').read_text(encoding='utf8'))
        case = data['cases'][0]
        case['occurrences'] = [dict(id='A', operationId='WRITE', phaseId='request', stepRef='S0', transactionRef='T1'),
                               dict(id='B', operationId='WRITE', phaseId='request', stepRef='S0', transactionRef='T2'),
                               dict(id='C', operationId='READ', phaseId='request', stepRef='S0'),
                               dict(id='D', operationId='WRITE', phaseId='request', stepRef='S0', transactionRef='T1')]
        case['relations'] = []
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            (root / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})
            page = interaction_page(model, multi_ops=('READ', 'WRITE'))
            selected = next(c for c in page['cases'] if c['id'] == case['id'])
            self.assertEqual(selected['occurrenceCount'], 3)
            self.assertEqual(page['coverage']['unexpandedRange'], 'not_enumerated')
            self.assertEqual(page['coverage']['mode'], 'manual_registration')
            self.assertNotIn(case['id'], [c['id'] for c in interaction_page(model, multi_ops=('RESET',))['cases']])
            with self.assertRaises(ValueError):
                interaction_page(model, multi_ops=('UNKNOWN',))

    def test_continuity_diagnostic_spans_timeline_pages(self):
        data = json.loads((self.model.root / 'analysis/interaction-preview.json').read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-02')
        case['expectations'] += [
            dict(id='POST-X', stepRef='S0', phase='post', observable='probe', value='1', sourceAnchorRefs=[]),
            dict(id='PRE-X', stepRef='S1', phase='pre', observable='probe', value='2', sourceAnchorRefs=[])]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            (root / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})
            for start, other in ((0, 'PRE-X'), (1, 'POST-X')):
                page = interaction_page(model, case_id=case['id'], start=start, size=1)
                self.assertIn(dict(code='discontinuous_literals', expectationIds=['POST-X', 'PRE-X']),
                              page['diagnostics'])
                self.assertIn(other, [e['id'] for e in page['diagnosticObservations']])

    def test_interval_relation_is_visible_from_each_endpoint_page(self):
        data = json.loads((self.model.root / 'analysis/interaction-preview.json').read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-02')
        case['steps'] += [dict(id='S2', edge=2, domainRef='CLK', stimuli={}),
                          dict(id='S3', edge=3, domainRef='CLK', stimuli={})]
        case['occurrences'] += [
            dict(id='RE', operationId='READ', phaseId='request', stepRef='S2'),
            dict(id='WE', operationId='WRITE', phaseId='request', stepRef='S3')]
        relation = dict(kind='during', domainRef='CLK', **{'from': 'R', 'to': 'W'},
                        fromEnd='RE', toEnd='WE')
        case['relations'] = [relation]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            (root / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})
            for start in range(4):
                page = interaction_page(model, case_id=case['id'], start=start, size=1)['case']
                self.assertEqual(page['relations'], [relation])
                self.assertEqual(set(page['relatedOccurrences']), {'R', 'W', 'RE', 'WE'})
                self.assertEqual(page['relatedOccurrences']['RE']['edge'], 2)
                self.assertEqual(page['relatedOccurrences']['RE']['domainRef'], 'CLK')

    def test_preview_reuses_version_and_reloads_replaced_file(self):
        raw = (self.model.root / 'analysis/interaction-preview.json').read_bytes()
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            path = root / 'analysis/interaction-preview.json'
            path.write_bytes(raw)
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})
            first = interaction_page(model)
            with patch.object(Path, 'open', side_effect=AssertionError('unexpected reread')):
                self.assertEqual(interaction_page(model)['previewDigest'], first['previewDigest'])
            data = json.loads(raw)
            data['title'] += ' updated'
            replacement = path.with_suffix('.tmp')
            replacement.write_text(json.dumps(data), encoding='utf8')
            os.replace(replacement, path)
            second = interaction_page(model)
            self.assertNotEqual(first['previewDigest'], second['previewDigest'])
            self.assertEqual(second['title'], data['title'])

    def test_symmetric_and_directional_pairs(self):
        a = interaction_page(self.model, matrix=(0, 0, 'same_edge'), size=12)
        counts = {(c['left'], c['right']): c['count'] for c in a['cells']}
        self.assertEqual(counts[('READ', 'WRITE')], 4)
        self.assertEqual(counts[('WRITE', 'READ')], 4)
        b = interaction_page(self.model, matrix=(0, 0, 'before'), size=12)
        counts = {(c['left'], c['right']): c['count'] for c in b['cells']}
        self.assertEqual(counts[('READ', 'WRITE')], 2)
        self.assertEqual(counts[('WRITE', 'READ')], 1)
        self.assertEqual(counts[('WRITE', 'WRITE')], 1)
        reverse = interaction_page(self.model, pair=('before', 'WRITE', 'READ'))
        self.assertEqual(reverse['total'], 1)
        self.assertEqual(reverse['cases'][0]['id'], 'OPC-FIFO-04')
        pair = interaction_page(self.model, pair=('same_edge', 'WRITE', 'READ'), size=1)
        self.assertEqual(pair['total'], 4)
        self.assertEqual(pair['next'], 1)

    def test_unregistered_interval_kinds_have_no_pairs_in_the_fixture(self):
        for kind in ('during', 'overlap', 'interrupted_by'):
            with self.subTest(kind=kind):
                page = interaction_page(self.model, matrix=(0, 0, kind), size=12)
                self.assertEqual(page['cells'], [])
                self.assertNotIn(kind, page['relationKinds'])
                listing = interaction_page(self.model, pair=(kind, 'READ', 'WRITE'))
                self.assertEqual((listing['total'], listing['cases']), (0, []))

    def test_registered_interval_relation_appears_in_matrix_and_listing(self):
        data = json.loads((self.model.root / 'analysis/interaction-preview.json').read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-02')
        case['steps'] += [dict(id='S2', edge=2, domainRef='CLK', stimuli={}),
                          dict(id='S3', edge=3, domainRef='CLK', stimuli={})]
        case['occurrences'] += [
            dict(id='RE', operationId='READ', phaseId='request', stepRef='S2'),
            dict(id='WE', operationId='WRITE', phaseId='request', stepRef='S3')]
        case['relations'] = [dict(kind='during', domainRef='CLK', **{'from': 'R', 'to': 'W'},
                                  fromEnd='RE', toEnd='WE')]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            (root / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})
            page = interaction_page(model, matrix=(0, 0, 'during'), size=12)
            self.assertIn('during', page['relationKinds'])
            self.assertEqual(page['cells'], [dict(left='READ', right='WRITE', count=1, diagonal=False, directed=True,
                                                  breakdown=dict(undefined=0, basisUnconfirmed=1, conflict=0,
                                                                 unassigned=1))])
            listing = interaction_page(model, pair=('during', 'READ', 'WRITE'))
            self.assertEqual([c['id'] for c in listing['cases']], [case['id']])
            self.assertEqual(interaction_page(model, matrix=(0, 0, 'overlap'), size=12)['cells'], [])

    def test_timeline_windows_keep_observation_phase_and_provenance(self):
        first = interaction_page(self.model, case_id='OPC-FIFO-02', size=1)
        self.assertEqual(first['nextStep'], 1)
        self.assertEqual(first['case']['expectations'][0]['phase'], 'post')
        self.assertEqual(first['case']['expectations'][0]['value'], '7')
        last = interaction_page(self.model, case_id='OPC-FIFO-02', start=1, size=1)
        self.assertIsNone(last['nextStep'])
        self.assertEqual(last['case']['steps'][0]['edge'], 1)
        self.assertEqual(first['previewDigest'], last['previewDigest'])
        self.assertFalse(last['behaviorVerified'])
        self.assertTrue(last['case']['expectations'][0]['sourceAnchorRefs'])
        relation = first['case']['relations'][0]
        self.assertEqual(relation['kind'], 'before')
        self.assertEqual(first['case']['relatedOccurrences'][relation['to']]['edge'], 1)
        self.assertEqual(first['case']['relatedOccurrences'][relation['to']]['stepIndex'], 1)
        self.assertEqual(last['case']['relations'][0], relation)

    def test_timeline_window_uses_compiled_indexes(self):
        data, cases, pairs, digest, indexes = load_interaction(self.model, indexed=True)
        key = 'OPC-FIFO-02'
        expected = interaction_page(self.model, case_id=key, size=1)
        class IndexedOnly(list):
            def __iter__(self):
                raise AssertionError('Full case scan during window lookup')
        case = dict(cases[key])
        for field in ('expectations', 'occurrences', 'relations', 'resourceRelations'):
            case[field] = IndexedOnly(case.get(field, []))
        selected = dict(cases, **{key: case})
        with patch('interaction_preview.load_interaction', return_value=(data, selected, pairs, digest, indexes)):
            actual = interaction_page(self.model, case_id=key, size=1)
        self.assertEqual(actual, expected)

    def test_invalid_profile_and_window(self):
        self.model.profile = 'other'
        with self.assertRaises(ValueError):
            interaction_page(self.model)
        self.model.profile = 'default'
        with self.assertRaises(ValueError):
            interaction_page(self.model, size=51, matrix=(0, 0, 'same_edge'))
        with self.assertRaises(KeyError):
            interaction_page(self.model, case_id='UNKNOWN')

    def test_isolated_missing_and_conflicting_expectations_are_reported(self):
        data = json.loads((self.model.root / 'analysis/interaction-preview.json').read_text(encoding='utf8'))
        case = data['cases'][0]
        case['expectations'].append(dict(case['expectations'][0], id='E9', value='1', sourceAnchorRefs=[]))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            (root / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})
            page = interaction_page(model, case_id=case['id'])
        self.assertIn(dict(code='missing_basis', expectationIds=['E9']), page['diagnostics'])
        self.assertIn(dict(code='conflicting_literals', expectationIds=['E0', 'E9']), page['diagnostics'])
        self.assertFalse(page['behaviorVerified'])

    def test_gaps_only_separates_stated_cases_from_missing_and_unanchored_ones(self):
        data = json.loads((self.model.root / 'analysis/interaction-preview.json').read_text(encoding='utf8'))
        ids = [c['id'] for c in data['cases']]
        clean, empty, blank = ids[0], ids[1], ids[2]
        anchor = 'ANC-TEST'
        for case in data['cases']:
            for e in case['expectations']:
                e['sourceAnchorRefs'] = [anchor]
        for case in data['cases']:
            if case['id'] == empty:
                case['expectations'] = []
            if case['id'] == blank:
                case['expectations'][0]['value'] = ''
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            (root / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S',
                                    records={anchor: dict(kind='Anchor', artifact='A')},
                                    resolved={anchor}, anchor_spans={anchor: dict(start=0, end=1)})
            everything = interaction_page(model, size=100)
            gaps = interaction_page(model, size=100, gaps_only=True)
            unanchored = SimpleNamespace(**dict(vars(model), resolved=set()))
            lost = interaction_page(unanchored, size=100, gaps_only=True)
        by_id = {c['id']: c['gaps'] for c in everything['cases']}
        self.assertEqual(by_id[clean], [])
        self.assertEqual(by_id[empty], ['no_expectation'])
        self.assertIn('missing_value', by_id[blank])
        self.assertEqual(everything['total'], len(ids))
        self.assertEqual({c['id'] for c in gaps['cases']}, {k for k, v in by_id.items() if v})
        self.assertNotIn(clean, {c['id'] for c in gaps['cases']})
        self.assertEqual(gaps['total'], len(gaps['cases']))
        # When the anchor stops resolving, previously clean cases become gaps (basis unresolved).
        self.assertIn(clean, {c['id'] for c in lost['cases']})
        self.assertIn('unresolved_basis', {g for c in lost['cases'] if c['id'] == clean for g in c['gaps']})

    def test_gaps_only_filters_a_pair_listing_too(self):
        everything = interaction_page(self.model, pair=('same_edge', 'WRITE', 'READ'), size=100)
        gaps = interaction_page(self.model, pair=('same_edge', 'WRITE', 'READ'), size=100, gaps_only=True)
        self.assertEqual(everything['total'], 4)
        self.assertTrue(all(c['gaps'] for c in gaps['cases']))
        self.assertLessEqual(gaps['total'], everything['total'])

    def test_gap_filter_reuses_diagnostics_for_snapshot(self):
        import interaction_preview
        with patch('interaction_preview.case_gaps', wraps=interaction_preview.case_gaps) as diagnose:
            first = interaction_page(self.model, gaps_only=True)
            calls = diagnose.call_count
            self.assertGreater(calls, 0)
            interaction_page(self.model, gaps_only=True, start=1)
            interaction_page(self.model, gaps_only=True, pair=('same_edge', 'WRITE', 'READ'))
            self.assertEqual(diagnose.call_count, calls)
            self.model.snapshot_id = 'new-snapshot'
            second = interaction_page(self.model, gaps_only=True)
            self.assertGreater(diagnose.call_count, calls)
            self.assertEqual(first['cases'], second['cases'])

    def test_gap_candidates_keep_undefined_unconfirmed_basis_and_conflict_apart(self):
        data = json.loads((self.model.root / 'analysis/interaction-preview.json').read_text(encoding='utf8'))
        anchor = 'ANC-TEST'
        for case in data['cases']:
            for e in case['expectations']:
                e['sourceAnchorRefs'] = [anchor]
        a, b, c, d = (x['id'] for x in data['cases'][:4])
        data['cases'][1]['expectations'] = []
        data['cases'][2]['expectations'][0]['value'] = ''
        first = data['cases'][0]['expectations'][0]
        first['value'] = '1'
        data['cases'][0]['expectations'].append(dict(first, id='E9', value='2'))
        data['cases'][3]['expectations'][0]['sourceAnchorRefs'] = ['ANC-MISSING']
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            (root / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S',
                                    records={anchor: dict(kind='Anchor', artifact='A')},
                                    resolved={anchor}, anchor_spans={anchor: dict(start=0, end=1)})
            records = gap_candidates(model)
            again = gap_candidates(model)
            only_conflict = gap_candidates(model, 'conflict')
        by_case = {}
        for r in records:
            by_case.setdefault(r['caseRefs'][0], set()).add(r['group'])
        self.assertEqual(by_case[a], {'conflict'})
        self.assertEqual(by_case[b], {'undefined'})
        self.assertEqual(by_case[c], {'undefined'})
        self.assertEqual(by_case[d], {'basis_unconfirmed'})
        self.assertEqual([r['id'] for r in records], [r['id'] for r in again])
        self.assertEqual(len({r['id'] for r in records}), len(records))
        self.assertTrue(all(r['reviewState'] == 'candidate' and r['disposition'] == 'open' and r['generated']
                            for r in records))
        self.assertEqual({r['group'] for r in only_conflict}, {'conflict'})
        self.assertEqual({r['kind'] for r in records if r['group'] == 'basis_unconfirmed'}, {'evidence_unconfirmed'})
        self.assertEqual([r['kind'] for r in only_conflict], ['conflicting_rules'])
        # Without a confirmed search scope, a missing expectation is never spec_missing.
        self.assertEqual({r['group']: r['gapClass'] for r in records},
                         {'conflict': 'conflict', 'undefined': 'evidence_unconfirmed',
                          'basis_unconfirmed': 'evidence_unconfirmed'})
        self.assertNotIn('spec_missing', {r['gapClass'] for r in records})
        # Both sides of a conflict are returned verbatim and no priority is invented.
        pair = only_conflict[0]
        self.assertEqual(sorted(e['id'] for e in pair['expectations']), sorted(pair['expectationRefs']))
        self.assertEqual({e['value'] for e in pair['expectations']}, {'1', '2'})
        self.assertIsNone(pair['priorityBasis'])

    def test_full_simultaneous_and_ordered_cases_match_the_independent_oracle(self):
        """OPC-FIFO-01 (same edge) and -02 (read then write) against docs/22 and specs/fifo.md, not the fixture."""
        spec = (self.model.root / 'specs/fifo.md').read_text(encoding='utf8')
        oracle = (ROOT / 'docs/22-fixture-test-oracles.md').read_text(encoding='utf8')
        depth = int(re.search(r'DEPTH=(\d+)', spec)[1])
        row = re.search(r'\|VP-FIFO-003-03\|[^|]*\|[^|]*\|([^|]*)\|', oracle)[1]
        # Oracle: full + simultaneous read/write accepts only the read and leaves DEPTH-1 entries.
        self.assertIn('readのみ受付', row)
        self.assertIn('occupancy=DEPTH-1', row)
        same = interaction_page(self.model, case_id='OPC-FIFO-01')['case']
        got = {(e['phase'], e['observable']): e['value'] for e in same['expectations']}
        self.assertEqual(got[('sample', 'wr_accept')], '0')
        self.assertEqual(got[('sample', 'rd_accept')], '1')
        self.assertEqual(got[('post', 'occupancy')], str(depth - 1))
        self.assertEqual(got[('post', 'write pointer')], '保持')
        self.assertEqual(len(same['steps']), 1)  # simultaneous: one edge, both requests
        self.assertEqual({o['stepRef'] for o in same['occurrences']}, {'S0'})
        ordered = interaction_page(self.model, case_id='OPC-FIFO-02')['case']
        by_step = {}
        for e in ordered['expectations']:
            by_step.setdefault(e['stepRef'], {})[(e['phase'], e['observable'])] = e['value']
        # Read first (8 -> 7), then the write is accepted (7 -> 8): the order is what differs.
        self.assertEqual(by_step['S0'][('post', 'occupancy')], str(depth - 1))
        self.assertEqual(by_step['S1'][('sample', 'wr_accept')], '1')
        self.assertEqual(by_step['S1'][('post', 'occupancy')], str(depth))
        edges = {s['id']: s['edge'] for s in ordered['steps']}
        self.assertLess(edges['S0'], edges['S1'])
        self.assertEqual({o['id']: o['stepRef'] for o in ordered['occurrences']}, {'R': 'S0', 'W': 'S1'})
        self.assertEqual(got[('pre', 'occupancy')], str(depth))
        self.assertEqual(by_step['S0'][('pre', 'occupancy')], str(depth))
        self.assertEqual(by_step['S1'][('pre', 'occupancy')], str(depth - 1))
        self.assertEqual(ordered['diagnostics'] if 'diagnostics' in ordered else [], [])
        pairs = interaction_page(self.model, matrix=(0, 0, 'same_edge'), size=12)
        counts = {(c['left'], c['right']): c['count'] for c in pairs['cells']}
        before = interaction_page(self.model, pair=('before', 'READ', 'WRITE'), size=100)
        self.assertIn('OPC-FIFO-02', {c['id'] for c in before['cases']})
        self.assertIn('OPC-FIFO-01', {c['id'] for c in interaction_page(
            self.model, pair=('same_edge', 'READ', 'WRITE'), size=100)['cases']})
        self.assertNotIn('OPC-FIFO-01', {c['id'] for c in before['cases']})
        self.assertTrue(counts[('READ', 'WRITE')])

    def test_ordered_case_matches_the_docs34_timing_table(self):
        """docs/34 section 6 OPC-FIFO-02 timing table, checked against the fixture and a mutated copy."""
        table = {
            'S0': dict(stimuli={'wr_en': '1', 'rd_en': '1'},
                       values={('pre', 'occupancy'): '8', ('sample', 'wr_accept'): '0', ('sample', 'rd_accept'): '1',
                               ('post', 'occupancy'): '7', ('post', 'rd_valid'): '1'}),
            'S1': dict(stimuli={'wr_en': '1', 'rd_en': '0'},
                       values={('pre', 'occupancy'): '7', ('sample', 'wr_accept'): '1', ('sample', 'rd_accept'): '0',
                               ('post', 'occupancy'): '8', ('post', 'rd_valid'): '0'}),
        }

        def mismatches(case):
            steps = {s['id']: s for s in case['steps']}
            got = {}
            for e in case['expectations']:
                got.setdefault(e['stepRef'], {})[(e['phase'], e['observable'])] = e['value']
            found = []
            for step_id, spec in table.items():
                for name, value in spec['stimuli'].items():
                    if steps[step_id]['stimuli'].get(name) != value:
                        found.append((step_id, name))
                for key, value in spec['values'].items():
                    if got.get(step_id, {}).get(key) != value:
                        found.append((step_id, key))
            return found

        data = json.loads((self.model.root / 'analysis/interaction-preview.json').read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-02')
        self.assertEqual(mismatches(case), [])
        broken = json.loads(json.dumps(case))
        next(e for e in broken['expectations'] if e['id'] == 'E5')['value'] = '1'
        broken['steps'][0]['stimuli']['wr_en'] = '0'
        self.assertEqual(mismatches(broken), [('S0', 'wr_en'), ('S0', ('sample', 'wr_accept'))])

    def test_same_operation_in_different_transactions_keeps_distinct_and_directional_pairs(self):
        """OPC-AT-05 / OPC-D02: WRITE x WRITE is not collapsed, and before keeps its direction."""
        base = json.loads((ROOT / 'examples/sync_fifo/analysis/interaction-preview.json').read_text(encoding='utf8'))

        def case(case_id, kind, first, second, offset=None):
            steps = [dict(id='S0', edge=0, domainRef='CLK'), dict(id='S1', edge=0 if kind == 'same_edge' else 1,
                                                                    domainRef='CLK')]
            if kind == 'same_edge':
                steps = steps[:1]
            return dict(id=case_id, title=case_id, initial='', steps=steps, expectations=[], resourceRelations=[],
                        occurrences=[dict(id='A', operationId='WRITE', phaseId='request', stepRef='S0', transactionRef=first),
                                     dict(id='B', operationId='WRITE', phaseId='request', stepRef=steps[-1]['id'],
                                          transactionRef=second)],
                        relations=[dict(kind=kind, domainRef='CLK', **{'from': 'A', 'to': 'B'},
                                        minOffset=0 if kind == 'same_edge' else 1, maxOffset=0 if kind == 'same_edge' else 1)])
        base['cases'] = [case('OPC-AXX-01', 'before', 'T1', 'T2'), case('OPC-AXX-02', 'before', 'T2', 'T1'),
                         case('OPC-AXX-03', 'same_edge', 'T2', 'T1'), case('OPC-AXX-04', 'same_edge', 'T1', 'T2'),
                         case('OPC-AXX-05', 'before', None, None)]
        with TemporaryDirectory() as folder:
            (Path(folder) / 'analysis').mkdir()
            (Path(folder) / 'analysis/interaction-preview.json').write_text(json.dumps(base), encoding='utf8')
            model = SimpleNamespace(root=Path(folder).resolve(), profile='default', snapshot_id='S', records={})
            before = {c['id']: c['pairs'] for c in interaction_page(
                model, pair=('before', 'WRITE', 'WRITE'), size=100)['cases']}
            same = {c['id']: c['pairs'] for c in interaction_page(
                model, pair=('same_edge', 'WRITE', 'WRITE'), size=100)['cases']}
            cell = interaction_page(model, matrix=(0, 0, 'before'), size=10)['cells']
        ids = lambda pairs: [p['id'] for p in pairs]
        self.assertEqual(ids(before['OPC-AXX-01']), ['before:WRITE[T1]>WRITE[T2]'])
        self.assertEqual(ids(before['OPC-AXX-02']), ['before:WRITE[T2]>WRITE[T1]'])  # reversed order: another ID
        self.assertEqual(ids(before['OPC-AXX-05']), ['before:WRITE>WRITE'])           # no guess without a transaction
        self.assertEqual(before['OPC-AXX-05'][0]['left']['transactionRef'], None)
        # same_edge is symmetric: T2/T1 and T1/T2 are one pair.
        self.assertEqual(ids(same['OPC-AXX-03']), ids(same['OPC-AXX-04']))
        self.assertEqual(ids(same['OPC-AXX-03']), ['same_edge:WRITE[T1]>WRITE[T2]'])
        self.assertEqual(len({p['id'] for pairs in before.values() for p in pairs}), 3)
        self.assertEqual(cell, [dict(left='WRITE', right='WRITE', count=3, diagonal=True, directed=True,
                                     breakdown=dict(undefined=3, basisUnconfirmed=0, conflict=0, unassigned=3))])  # the operation matrix keeps its meaning
        for bad in ('', '  ', 5, 'x' * 129, 'T1]>WRITE[T2', 'a:b', 'a b'):
            base['cases'] = [case('OPC-AXX-09', 'before', bad, 'T2')]
            with TemporaryDirectory() as folder:
                (Path(folder) / 'analysis').mkdir()
                (Path(folder) / 'analysis/interaction-preview.json').write_text(json.dumps(base), encoding='utf8')
                model = SimpleNamespace(root=Path(folder).resolve(), profile='default', snapshot_id='S', records={})
                with self.assertRaises(ValueError, msg=repr(bad)):
                    interaction_page(model, size=5)

    def test_pair_keeps_all_occurrences_in_one_case(self):
        from sael.combination.interaction_preview import relation_pairs
        case = dict(id='CASE', occurrences=[
            dict(id='A', operationId='WRITE', transactionRef='T', phaseId='request', stepRef='S0'),
            dict(id='B', operationId='WRITE', transactionRef='T', phaseId='accept', stepRef='S1'),
            dict(id='C', operationId='WRITE', transactionRef='T', phaseId='complete', stepRef='S2')],
            relations=[dict(kind='before', **{'from': 'A', 'to': 'B'}),
                       dict(kind='before', **{'from': 'B', 'to': 'C'})])
        pairs = relation_pairs(case)
        self.assertEqual(len(pairs), 1)
        self.assertEqual([(m['fromOccurrence']['id'], m['toOccurrence']['id']) for m in pairs[0]['members']],
                         [('A', 'B'), ('B', 'C')])
        self.assertEqual(pairs[0]['members'][1]['toOccurrence']['phaseId'], 'complete')

    def test_same_and_distinct_resources_are_exposed_per_case(self):
        """OPC-AT-05: same vs distinct resource relations are returned, never inferred."""
        base = json.loads((ROOT / 'examples/sync_fifo/analysis/interaction-preview.json').read_text(encoding='utf8'))

        def case(case_id, kind):
            occ = [dict(id=i, operationId='WRITE', phaseId='request', stepRef='S0', transactionRef=t, resourceLabel=r)
                   for i, t, r in (('A', 'T1', 'r1'), ('B', 'T2', 'r2'))]
            return dict(id=case_id, title=case_id, initial='', steps=[dict(id='S0', edge=0, domainRef='CLK')],
                        expectations=[], occurrences=occ,
                        relations=[dict(kind='same_edge', domainRef='CLK', **{'from': 'A', 'to': 'B'},
                                        minOffset=0, maxOffset=0)],
                        resourceBindings=[dict(label='r1'), dict(label='r2')],
                        resourceRelations=[] if kind is None else [dict(kind=kind, leftLabel='r1', rightLabel='r2')])
        base['cases'] = [case('OPC-RS-01', 'same'), case('OPC-RS-02', 'distinct'), case('OPC-RS-03', None)]
        with TemporaryDirectory() as folder:
            (Path(folder) / 'analysis').mkdir()
            (Path(folder) / 'analysis/interaction-preview.json').write_text(json.dumps(base), encoding='utf8')
            model = SimpleNamespace(root=Path(folder).resolve(), profile='default', snapshot_id='S', records={})
            got = {k: interaction_page(model, case_id=k)['case']['resourceRelations'] for k in
                   ('OPC-RS-01', 'OPC-RS-02', 'OPC-RS-03')}
        self.assertEqual([r['kind'] for r in got['OPC-RS-01']], ['same'])
        self.assertEqual([r['kind'] for r in got['OPC-RS-02']], ['distinct'])
        self.assertEqual(got['OPC-RS-03'], [])
        with TemporaryDirectory() as folder:
            (Path(folder) / 'analysis').mkdir()
            (Path(folder) / 'analysis/interaction-preview.json').write_text(json.dumps(base), encoding='utf8')
            model = SimpleNamespace(root=Path(folder).resolve(), profile='default', snapshot_id='S', records={})
            pairs = {c['id']: c['pairs'] for c in interaction_page(
                model, pair=('same_edge', 'WRITE', 'WRITE'), size=10)['cases']}
        self.assertEqual([p['id'] for p in pairs['OPC-RS-01']], ['same_edge:WRITE[T1]>WRITE[T2]@same'])
        self.assertEqual([p['id'] for p in pairs['OPC-RS-02']], ['same_edge:WRITE[T1]>WRITE[T2]@distinct'])
        self.assertEqual([p['id'] for p in pairs['OPC-RS-03']], ['same_edge:WRITE[T1]>WRITE[T2]@unknown'])
        self.assertEqual(len({p[0]['id'] for p in pairs.values()}), 3)

    def test_manual_registrations_survive_transaction_and_resource_labels(self):
        """OPC-AT-05: adding transaction/resource labels keeps every registered case and its coverage."""
        base = json.loads((ROOT / 'examples/sync_fifo/analysis/interaction-preview.json').read_text(encoding='utf8'))

        def case(case_id, labelled):
            occ = [dict(id=i, operationId='WRITE', phaseId='request', stepRef='S0') for i in ('A', 'B')]
            occ.append(dict(id='C', operationId='READ', phaseId='request', stepRef='S0'))
            if labelled:
                for o, t, r in zip(occ, ('T1', 'T2'), ('r1', 'r2')):
                    o.update(transactionRef=t, resourceLabel=r)
            return dict(id=case_id, title=case_id, initial='', steps=[dict(id='S0', edge=0, domainRef='CLK')],
                        expectations=[], occurrences=occ,
                        relations=[dict(kind='same_edge', domainRef='CLK', **{'from': 'A', 'to': 'B'},
                                        minOffset=0, maxOffset=0)],
                        resourceBindings=[dict(label='r1'), dict(label='r2')] if labelled else [],
                        resourceRelations=[dict(kind='distinct', leftLabel='r1', rightLabel='r2')] if labelled else [])

        def observe(cases):
            data = dict(base, cases=cases)
            with TemporaryDirectory() as folder:
                (Path(folder) / 'analysis').mkdir()
                (Path(folder) / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
                model = SimpleNamespace(root=Path(folder).resolve(), profile='default', snapshot_id='S', records={})
                multi = interaction_page(model, multi_ops=('WRITE',), size=100)
                listing = interaction_page(model, size=100)
                single = {c['id']: interaction_page(model, case_id=c['id'])['case'] for c in cases}
                pair = interaction_page(model, pair=('same_edge', 'WRITE', 'WRITE'), size=100)
            return multi, listing, single, pair

        ids = ['OPC-MR-01', 'OPC-MR-02']
        before = observe([case(i, False) for i in ids])
        after = observe([case(i, True) for i in ids])
        for multi, listing, single, pair in (before, after):
            self.assertEqual(multi['coverage']['mode'], 'manual_registration')
            self.assertEqual(multi['coverage']['unexpandedRange'], 'not_enumerated')
            self.assertEqual([c['id'] for c in listing['cases']], ids)
            self.assertEqual(listing['total'], 2)
            self.assertEqual(set(single), set(ids))
            self.assertEqual([c['id'] for c in pair['cases']], ids)
        # Without transaction IDs the two WRITEs are not separate instances (no guessing), so no 3-action case.
        self.assertEqual(before[0]['total'], 0)
        self.assertEqual(before[0]['coverage']['explored'], 0)
        # With them, both registered cases are listed as 3-action cases and counted as explored.
        self.assertEqual([c['id'] for c in after[0]['cases']], ids)
        self.assertEqual([c['occurrenceCount'] for c in after[0]['cases']], [3, 3])
        self.assertEqual(after[0]['coverage']['explored'], 2)
        self.assertEqual(after[0]['coverage']['maxOperations'], before[0]['coverage']['maxOperations'])
        self.assertEqual([p['id'] for c in after[3]['cases'] for p in c['pairs']],
                         ['same_edge:WRITE[T1]>WRITE[T2]@distinct'] * 2)
        self.assertEqual([p['id'] for c in before[3]['cases'] for p in c['pairs']], ['same_edge:WRITE>WRITE'] * 2)
        for key in ids:
            self.assertEqual(after[2][key]['occurrences'][0]['transactionRef'], 'T1')
            self.assertEqual(after[2][key]['resourceRelations'][0]['kind'], 'distinct')
            self.assertEqual(before[2][key]['resourceRelations'], [])
        bad = dict(case('OPC-MR-09', True))
        bad['occurrences'] = [dict(o, transactionRef='bad id') for o in bad['occurrences'][:1]] + bad['occurrences'][1:]
        with self.assertRaises(ValueError):
            observe([bad])

    def test_status_axes_stay_independent(self):
        from interaction_preview import case_status, _status_index
        case = dict(expectations=[dict(id='E', sourceAnchorRefs=['ANC-1'], stepRef='S0', phase='sample',
                                       observable='x', value='1')], steps=[dict(id='S0', edge=0, domainRef='CLK')])
        trace = lambda i, to: dict(id=i, relation='verified_by', from_=None, to=dict(id=to), scope=['p'])
        def make(reviews=(), runs=(), states=None, traces=('T1',)):
            records = []
            for t in traces:
                record = trace(t, 'PAT')
                record['from'] = dict(id='REQ-1')
                records.append(record)
            return SimpleNamespace(
                profile='p', snapshot_id='S', records={'ANC-1': dict(kind='Anchor', artifact='A')},
                resolved={'ANC-1'}, anchor_spans={'ANC-1': (1, 2)},
                by_kind=dict(Requirement=[dict(id='REQ-1', sourceAnchors=['ANC-1'])],
                             VerificationPattern=[dict(id='PAT', expected=[dict(id='CP')])],
                             Trace=records, EvidenceRun=list(runs)),
                reviews={k: dict(decision=v) for k, v in dict(reviews).items()},
                valid_traces={'T1'}, runs=states or {})
        run = lambda i, status: dict(id=i, profileId='p', provenance='simulation',
                                     results=[dict(patternId='PAT', checkpointId='CP', status=status)])
        status = lambda model: case_status(model, case)
        self.assertEqual(status(make(traces=()))['plan']['state'], 'unplanned')
        self.assertEqual(status(make(traces=()))['execution']['state'], 'not_run')
        self.assertEqual(status(make())['plan']['state'], 'planned_candidate')
        planned = dict(reviews={'T1': 'approved'})
        self.assertEqual(status(make(**planned))['plan']['state'], 'planned')
        self.assertEqual(status(make(**planned))['execution']['state'], 'not_run')
        self.assertEqual(status(make(runs=[run('R', 'pass')], states={'R': 'current'}, **planned))['execution']['state'], 'pass')
        self.assertEqual(status(make(runs=[run('R', 'pass')], states={'R': 'stale'}, **planned))['execution']['state'], 'stale')
        self.assertEqual(status(make(runs=[run('R', 'fail')], states={'R': 'current'}, **planned))['execution']['state'], 'fail')
        result = status(make(runs=[run('R', 'fail')], states={'R': 'current'}, **planned))
        self.assertEqual(result['specification']['state'], 'stated')
        self.assertFalse(result['behaviorVerified'])
        model = make(runs=[run('R', 'pass')], states={'R': 'current'}, **planned)
        model.by_kind['VerificationPattern'][0]['expected'].append(dict(id='CP2'))
        self.assertEqual(status(model)['execution']['state'], 'partial')
        model = make(runs=[run('R', 'pass')], states={'R': 'current'}, **planned)
        model.by_kind['Trace'][0]['to']['fieldId'] = 'CP2'
        self.assertEqual(status(model)['execution']['state'], 'not_run')
        duplicate = run('R', 'pass')
        duplicate['results'].append(dict(duplicate['results'][0], status='fail'))
        model = make(runs=[duplicate], states={'R': 'current'}, **planned)
        self.assertEqual(status(model)['execution']['state'], 'inconclusive')
        self.assertIs(_status_index(model), _status_index(model))
        self.assertEqual(status(SimpleNamespace(profile='p', snapshot_id='S', records={}))['plan']['state'],
                         'no_requirement')
        self.assertEqual(status(SimpleNamespace(profile='p', snapshot_id='S', records={}))['specification']['groups'],
                         ['basis_unconfirmed'])

    def test_execution_axis_in_pages_and_filter(self):
        """OPC-AT-10: execution state (not_run/stale/fail) is returned and filterable apart from spec gaps."""
        base = json.loads((ROOT / 'examples/sync_fifo/analysis/interaction-preview.json').read_text(encoding='utf8'))
        cases = base['cases'][:3]
        anchors = ['ANC-A', 'ANC-B', 'ANC-C']
        for case, anchor in zip(cases, anchors):
            for e in case['expectations']:
                e['sourceAnchorRefs'] = [anchor]
        data = dict(base, cases=cases)
        run = lambda i, status: dict(id=i, profileId='default', provenance='simulation',
                                     results=[dict(patternId='PAT-' + i, checkpointId='CP', status=status)])
        with TemporaryDirectory() as folder:
            (Path(folder) / 'analysis').mkdir()
            (Path(folder) / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            reqs = [dict(id='REQ-' + a, sourceAnchors=[a]) for a in anchors]
            traces = [dict(id='T-' + a, relation='verified_by', to=dict(id='PAT-' + r), scope=['default'],
                           **{'from': dict(id='REQ-' + a)})
                      for a, r in zip(anchors, ('X', 'Y', 'Z'))]
            model = SimpleNamespace(
                root=Path(folder).resolve(), profile='default', snapshot_id='S', records={},
                by_kind=dict(Requirement=reqs, Trace=traces,
                             VerificationPattern=[dict(id='PAT-' + r, expected=[dict(id='CP')])
                                                  for r in ('X', 'Y', 'Z')],
                             EvidenceRun=[run('X', 'fail'), run('Y', 'pass')]),
                reviews={t['id']: dict(decision='approved') for t in traces},
                valid_traces={t['id'] for t in traces}, runs={'X': 'current', 'Y': 'stale'})
            ids = [c['id'] for c in cases]
            plain = interaction_page(model, size=100)
            self.assertNotIn('status', plain['cases'][0])
            everything = interaction_page(model, size=100, execution='all')
            self.assertEqual({c['id']: c['status']['execution'] for c in everything['cases']},
                             dict(zip(ids, ('fail', 'stale', 'not_run'))))
            self.assertEqual({c['id']: c['status']['execution'] for c in interaction_page(
                model, size=100, execution='fail')['cases']}, {ids[0]: 'fail'})
            stale = interaction_page(model, size=100, execution='stale')
            self.assertEqual([c['id'] for c in stale['cases']], [ids[1]])
            self.assertEqual(stale['total'], 1)
            self.assertEqual([c['id'] for c in interaction_page(model, size=100, execution='not_run')['cases']], [ids[2]])
            self.assertEqual(interaction_page(model, size=100, execution='pass')['total'], 0)
            # Spec gaps are a separate axis: a failing case still reports its own gaps unchanged.
            for c in everything['cases']:
                self.assertEqual(c['gaps'], plain['cases'][ids.index(c['id'])]['gaps'])
            both = interaction_page(model, size=100, execution='fail', gaps_only=True)
            self.assertTrue(set(c['id'] for c in both['cases']) <= {ids[0]})
            for c in both['cases']:
                self.assertTrue(c['gaps'])
            with self.assertRaises(ValueError):
                interaction_page(model, execution='failed')

    def _model_for(self, data, folder):
        (Path(folder) / 'analysis').mkdir()
        (Path(folder) / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
        return SimpleNamespace(root=Path(folder).resolve(), profile='default', snapshot_id='S', records={})

    def _fixture(self):
        return json.loads((ROOT / 'examples/sync_fifo/analysis/interaction-preview.json').read_text(encoding='utf8'))

    def test_transaction_resource_relation_needs_different_transactions_or_a_shared_resource(self):
        base = self._fixture()

        def case(case_id, first, second, resource=None):
            occ = [dict(id=i, operationId='WRITE', phaseId='request', stepRef='S0', transactionRef=t,
                        **({'resourceLabel': resource} if resource else {}))
                   for i, t in (('A', first), ('B', second))]
            return dict(id=case_id, title=case_id, initial='', steps=[dict(id='S0', edge=0, domainRef='CLK')],
                        expectations=[], occurrences=occ, resourceRelations=[],
                        resourceBindings=[dict(label=resource)] if resource else [],
                        relations=[dict(kind='same_edge', domainRef='CLK', **{'from': 'A', 'to': 'B'},
                                        minOffset=0, maxOffset=0)])
        base['cases'] = [case('OPC-TR-01', 'T1', 'T2'), case('OPC-TR-02', 'T1', 'T1'),
                         case('OPC-TR-03', None, None, 'r1'), case('OPC-TR-04', None, None)]
        with TemporaryDirectory() as folder:
            model = self._model_for(base, folder)
            matrix = interaction_page(model, matrix=(0, 0, 'transaction_resource'), size=12)
            listing = interaction_page(model, pair=('transaction_resource', 'WRITE', 'WRITE'), size=100)
        self.assertNotIn('transaction_resource', matrix['relationKinds'])
        self.assertEqual([(c['left'], c['right'], c['count'], c['directed']) for c in matrix['cells']],
                         [('WRITE', 'WRITE', 2, False)])
        self.assertEqual({c['id'] for c in listing['cases']}, {'OPC-TR-01', 'OPC-TR-03'})
        self.assertNotIn('OPC-TR-02', {c['id'] for c in listing['cases']})
        self.assertNotIn('OPC-TR-04', {c['id'] for c in listing['cases']})

    def test_matrix_cells_split_gap_axes_without_summing_them(self):
        base = self._fixture()
        for case in base['cases']:
            case['expectations'] = []
        with TemporaryDirectory() as folder:
            model = self._model_for(base, folder)
            cells = interaction_page(model, matrix=(0, 0, 'same_edge'), size=12)['cells']
        self.assertTrue(cells)
        for cell in cells:
            self.assertEqual(cell['breakdown']['undefined'], cell['count'])
            self.assertEqual((cell['breakdown']['basisUnconfirmed'], cell['breakdown']['conflict']), (0, 0))
            self.assertEqual(cell['breakdown']['unassigned'], cell['count'])

    def _opc(self, case_id, data, folder):
        model = self._model_for(data, folder)
        return interaction_page(model, case_id=case_id)

    def _ordered_case(self, data, *, expectations_at_s1=True):
        case = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-02')
        if not expectations_at_s1:
            case['expectations'] = [e for e in case['expectations'] if e['stepRef'] != 'S1']
        return case

    def test_opc_interval_findings_depend_on_observation_at_the_second_occurrence(self):
        for kind, code in (('overlap', 'OPC-03'), ('interrupted_by', 'OPC-07')):
            for stated in (True, False):
                with self.subTest(kind=kind, stated=stated):
                    data = self._fixture()
                    case = self._ordered_case(data, expectations_at_s1=stated)
                    case['steps'] += [dict(id='S2', edge=2, domainRef='CLK', stimuli={}),
                                      dict(id='S3', edge=3, domainRef='CLK', stimuli={})]
                    case['occurrences'] += [dict(id='RE', operationId='READ', phaseId='request', stepRef='S2'),
                                            dict(id='WE', operationId='WRITE', phaseId='request', stepRef='S3')]
                    case['relations'] = [dict(kind=kind, domainRef='CLK', **{'from': 'R', 'to': 'W'},
                                              fromEnd='RE', toEnd='WE')]
                    with TemporaryDirectory() as folder:
                        found = self._opc(case['id'], data, folder)['opcDiagnostics']
                    codes = [f['code'] for f in found]
                    self.assertEqual(codes.count(code), 0 if stated else 1)
                    if not stated:
                        finding = next(f for f in found if f['code'] == code)
                        self.assertEqual((finding['caseId'], finding['occurrenceIds'], finding['stepRef']),
                                         (case['id'], ['R', 'W'], 'S1'))
                        self.assertEqual(finding['reviewState'], 'candidate')

    def test_opc_same_edge_without_observation_is_a_simultaneity_candidate(self):
        data = self._fixture()
        case = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-01')
        with TemporaryDirectory() as folder:
            stated = self._opc(case['id'], data, folder)['opcDiagnostics']
        case['expectations'] = []
        with TemporaryDirectory() as folder:
            silent = self._opc(case['id'], data, folder)['opcDiagnostics']
        self.assertNotIn('OPC-01', [f['code'] for f in stated])
        self.assertIn('OPC-01', [f['code'] for f in silent])

    def test_opc_multi_transaction_order_needs_an_observation_and_distinct_transactions(self):
        for first, second, expected in (('T1', 'T2', 1), ('T1', 'T1', 0)):
            with self.subTest(first=first, second=second):
                data = self._fixture()
                case = self._ordered_case(data, expectations_at_s1=False)
                occurrences = {o['id']: o for o in case['occurrences']}
                occurrences['R']['transactionRef'] = first
                occurrences['W']['transactionRef'] = second
                with TemporaryDirectory() as folder:
                    codes = [f['code'] for f in self._opc(case['id'], data, folder)['opcDiagnostics']]
                self.assertEqual(codes.count('OPC-06'), expected)

    def test_opc_boundary_phase_needs_an_observation_at_its_edge(self):
        data = self._fixture()
        for phase in data['operations']['READ']['phases']:
            phase['kind'] = 'complete'
        case = self._ordered_case(data)
        with TemporaryDirectory() as folder:
            stated = [f for f in self._opc(case['id'], data, folder)['opcDiagnostics'] if f['code'] == 'OPC-04']
        case['expectations'] = [e for e in case['expectations'] if e['stepRef'] != 'S0']
        with TemporaryDirectory() as folder:
            silent = [f for f in self._opc(case['id'], data, folder)['opcDiagnostics'] if f['code'] == 'OPC-04']
        self.assertEqual(stated, [])
        self.assertEqual([(f['occurrenceIds'], f['stepRef']) for f in silent], [(['R'], 'S0')])

    def test_opc_resource_condition_is_missing_until_both_occurrences_are_bound(self):
        data = self._fixture()
        case = self._ordered_case(data)
        with TemporaryDirectory() as folder:
            unbound = [f['code'] for f in self._opc(case['id'], data, folder)['opcDiagnostics']]
        case['resourceBindings'] = [dict(label='r1'), dict(label='r2')]
        occurrences = {o['id']: o for o in case['occurrences']}
        occurrences['R']['resourceLabel'] = 'r1'
        occurrences['W']['resourceLabel'] = 'r2'
        case['resourceRelations'] = [dict(kind='distinct', leftLabel='r1', rightLabel='r2')]
        with TemporaryDirectory() as folder:
            bound = [f['code'] for f in self._opc(case['id'], data, folder)['opcDiagnostics']]
        self.assertIn('OPC-05', unbound)
        self.assertNotIn('OPC-05', bound)

    def test_opc_anchored_but_unplanned_case_is_flagged_and_unanchored_is_not(self):
        data = self._fixture()
        case = self._ordered_case(data)
        with TemporaryDirectory() as folder:
            page = self._opc(case['id'], data, folder)
        self.assertEqual(page['opcNotDerived'], ['OPC-02', 'OPC-08', 'OPC-10'])
        flagged = [f for f in page['opcDiagnostics'] if f['code'] == 'OPC-09']
        self.assertEqual(len(flagged), 1)
        self.assertEqual(flagged[0]['expectationIds'], [e['id'] for e in case['expectations'] if e['sourceAnchorRefs']])
        for e in case['expectations']:
            e['sourceAnchorRefs'] = []
        with TemporaryDirectory() as folder:
            unanchored = self._opc(case['id'], data, folder)['opcDiagnostics']
        self.assertNotIn('OPC-09', [f['code'] for f in unanchored])

    def _presented_then_accepted(self, data, accept_step):
        data['operations']['WRITE']['phases'].append(dict(id='accept', domainRef='CLK'))
        case = self._ordered_case(data, expectations_at_s1=False)
        case['occurrences'] = [dict(id='V', operationId='WRITE', phaseId='request', stepRef='S0', transactionRef='T1'),
                               dict(id='A', operationId='WRITE', phaseId='accept', stepRef=accept_step, transactionRef='T1')]
        case['relations'] = [dict(kind='before', domainRef='CLK', **{'from': 'V', 'to': 'A'}, minOffset=1, maxOffset=1)]
        case['resourceRelations'] = []
        return case

    def test_opc_presented_valid_and_accept_are_separate_occurrences(self):
        data = self._fixture()
        case = self._presented_then_accepted(data, 'S1')
        with TemporaryDirectory() as folder:
            model = self._model_for(data, folder)
            page = interaction_page(model, case_id=case['id'])
            pairs = interaction_page(model, pair=('before', 'WRITE', 'WRITE'), size=100)
        self.assertEqual([(o['id'], o['phaseId'], o['stepRef']) for o in page['case']['occurrences']],
                         [('V', 'request', 'S0'), ('A', 'accept', 'S1')])
        self.assertEqual([p['id'] for c in pairs['cases'] if c['id'] == case['id'] for p in c['pairs']],
                         ['before:WRITE[T1]>WRITE[T1]'])

    def test_opc_accept_on_the_presentation_edge_is_not_a_later_accept(self):
        data = self._fixture()
        self._presented_then_accepted(data, 'S0')
        with TemporaryDirectory() as folder:
            model = self._model_for(data, folder)
            with self.assertRaisesRegex(ValueError, 'before offset'):
                interaction_page(model, case_id='OPC-FIFO-02')

    def _cross_domain_case(self, data, relations=()):
        data['operations']['WRITE']['phases'].append(dict(id='request_b', domainRef='CLK2'))
        return dict(id='OPC-XD-01', title='cross', initial='', expectations=[],
                    steps=[dict(id='S0', edge=0, domainRef='CLK', stimuli={}),
                           dict(id='S1', edge=0, domainRef='CLK2', stimuli={})],
                    occurrences=[dict(id='R', operationId='READ', phaseId='request', stepRef='S0', resourceLabel='r1'),
                                 dict(id='W', operationId='WRITE', phaseId='request_b', stepRef='S1', resourceLabel='r2')],
                    relations=list(relations), resourceBindings=[dict(label='r1'), dict(label='r2')],
                    resourceRelations=[dict(kind='distinct', leftLabel='r1', rightLabel='r2')])

    def test_cross_domain_case_is_unexpanded_and_resource_stays_separate(self):
        data = self._fixture()
        cross = self._cross_domain_case(data)
        data['cases'] = [cross, data['cases'][0]]
        with TemporaryDirectory() as folder:
            model = self._model_for(data, folder)
            page = interaction_page(model, case_id=cross['id'])
            listing = interaction_page(model, size=100)
            same_edge = interaction_page(model, pair=('same_edge', 'READ', 'WRITE'), size=100)
        self.assertEqual(page['crossDomain']['domains'], ['CLK', 'CLK2'])
        self.assertEqual(page['crossDomain']['expansion'], 'cross_domain_unexpanded')
        pair = page['crossDomain']['classification']['pairs']
        self.assertEqual(pair, [dict(occurrences=['R', 'W'], timing='cross_domain_unexpanded', edgeRelation='unknown',
                                     transaction='unknown', resource='distinct')])
        self.assertEqual(page['case']['resourceRelations'], cross['resourceRelations'])
        flags = {c['id']: c['crossDomain'] for c in listing['cases']}
        self.assertEqual(flags, {cross['id']: True, 'OPC-FIFO-01': False})
        self.assertNotIn(cross['id'], [c['id'] for c in same_edge['cases']])

    def test_single_domain_case_has_no_cross_domain_section(self):
        self.assertIsNone(interaction_page(self.model, case_id='OPC-FIFO-02')['crossDomain'])

    def test_cross_domain_temporal_relation_is_still_rejected(self):
        data = self._fixture()
        cross = self._cross_domain_case(data, relations=[dict(kind='before', domainRef='CLK', **{'from': 'R', 'to': 'W'},
                                                              minOffset=1, maxOffset=1)])
        data['cases'] = [cross]
        with TemporaryDirectory() as folder:
            model = self._model_for(data, folder)
            with self.assertRaisesRegex(ValueError, 'shared domain'):
                interaction_page(model)


if __name__ == '__main__':
    unittest.main()
