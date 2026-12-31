from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gap_drafts


class GapDraftTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.model = SimpleNamespace(root=Path(self.temp.name).resolve(), snapshot_id='S', profile='default', resolved={'A'})
        self.ctx = dict(snapshotId='S', profileId='default', previewDigest='D',
                        anchors={'A': dict(text='original', textDigest='hash')})
        self.patch = patch.object(gap_drafts, 'context', return_value=self.ctx)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.operations_patch = patch.object(gap_drafts, 'case_operations', return_value=[])
        self.operations_patch.start()
        self.addCleanup(self.operations_patch.stop)
        self.body = dict(expectedSnapshotId='S', profileId='default', previewDigest='D', caseId='C',
                         expectationId='E', anchorId='A', draftId=None, expectedRevision=0,
                         requestId='a'*32, replacement='new text', reason='reason')

    def test_draft_work_pages_preserve_exact_anchor_scope(self):
        first = gap_drafts.save(self.model, self.body)
        requirements = [f'R{i:03}' for i in range(61)]
        links = dict(status='candidate_only', targets=[], targetCount=0,
                     byRequirement={r: 'no_link' for r in requirements})
        standing = dict(requirements=requirements, obligations=[], patterns=[], rtl=links, verification=links)
        with patch('sael.analysis.gap_workbench.downstream', return_value=standing) as downstream, \
             patch.object(gap_drafts, 'gap_candidates', return_value=[]), \
             patch.object(gap_drafts, 'case_operations', return_value=[]):
            args = (self.model, 'C', 'E', first['draftId'], 1)
            a = gap_drafts.draft_work_page(*args)
            b = gap_drafts.draft_work_page(*args, offset=a['nextOffset'])
            self.assertEqual([r['requirementId'] for r in a['items'] + b['items']], requirements)
            self.assertEqual((a['nextOffset'], b['nextOffset'], b['total']), (50, None, 61))
            self.assertEqual((b['draftId'], b['anchorId'], b['execution']), (first['draftId'], 'A', 'not_assessed'))
            downstream.assert_called_with(self.model, dict(sourceAnchorRefs=['A']), index=None)
            with self.assertRaises(ValueError):
                gap_drafts.draft_work_page(*args, offset=62)
            with self.assertRaises(gap_drafts.DraftConflict):
                gap_drafts.draft_work_page(self.model, 'C', 'E', first['draftId'], 2)

    def test_nested_work_pages_reject_unrelated_requirements(self):
        first = gap_drafts.save(self.model, self.body)
        obligations = [f'O{i:03}' for i in range(61)]
        self.model.records = {oid: dict(requirementId='R1') for oid in obligations}
        standing = dict(requirements=['R1'], obligations=obligations, patterns=[])
        states = {oid: dict(patternIds=[f'P{i:03}']) for i, oid in enumerate(obligations)}
        with patch('sael.analysis.gap_workbench.downstream', return_value=standing), \
             patch('sael.analysis.gap_impact.obligation_work', return_value=states):
            args = (self.model, 'C', 'E', first['draftId'], 1, 'R1')
            a = gap_drafts.draft_nested_work_page(*args, 'obligations')
            b = gap_drafts.draft_nested_work_page(*args, 'obligations', a['nextOffset'])
            self.assertEqual([v['id'] for v in a['items'] + b['items']], obligations)
            self.assertIsNone(b['nextOffset'])
            p = gap_drafts.draft_nested_work_page(*args, 'patterns', 50)
            self.assertEqual([v['id'] for v in p['items']], [f'P{i:03}' for i in range(50, 61)])
            with self.assertRaises(ValueError):
                gap_drafts.draft_nested_work_page(self.model, 'C', 'E', first['draftId'], 1, 'OTHER', 'patterns')

    def test_removed_target_recheck_preserves_stale_draft(self):
        first = gap_drafts.save(self.model, self.body)
        self.patch.stop()
        with patch.object(gap_drafts, 'interaction_observation', side_effect=KeyError('removed')):
            result = gap_drafts.recheck(self.model, 'C', 'E', first['draftId'], 1, 'b'*32, 'target removed')
        self.assertEqual(result['outcome'], 'stale')
        self.assertIsNone(result['currentImpact'])
        self.assertFalse(result['gapResolved'])
        self.assertIn('target', result['conflict'])

    def test_recheck_rolls_back_when_external_basis_changes(self):
        first = gap_drafts.save(self.model, self.body)
        def changed():
            raise gap_drafts.DraftConflict('external edit')
        with patch.object(gap_drafts, 'draft_impact', return_value={}), self.assertRaisesRegex(
                gap_drafts.DraftConflict, 'external edit'):
            gap_drafts.recheck(self.model, 'C', 'E', first['draftId'], 1, 'd'*32, 'check',
                               verify_current=changed)
        self.assertEqual(gap_drafts.list_rechecks(self.model, first['draftId']), [])

    def test_revision_replay_and_conflict(self):
        first = gap_drafts.save(self.model, self.body)
        self.assertEqual(gap_drafts.save(self.model, self.body), first)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, dict(self.body, reason='different'))
        update = dict(self.body, draftId=first['draftId'], expectedRevision=1, requestId='b'*32)
        second = gap_drafts.save(self.model, update)
        self.assertEqual(second['revision'], 2)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, dict(update, requestId='c'*32))
        drafts, count = gap_drafts.list_drafts(self.model, 'C', 'E')
        self.assertEqual((count, drafts[0]['revision']), (1, 2))
        self.assertEqual(list(self.model.root.glob('*.md')), [])

    def test_review_choices_filter_before_limit_and_use_current_heads(self):
        gap = dict(caseRefs=['C'], expectationRefs=['E'], sourceAnchorRefs=['A'], interactionDigest='D')
        old = gap_drafts.save(self.model, self.body)
        self.ctx.update(snapshotId='old')
        self.model.snapshot_id = 'old'
        for i in range(1, 46):
            gap_drafts.save(self.model, dict(self.body, expectedSnapshotId='old', requestId=f'{i:032x}'))
        self.ctx.update(snapshotId='S')
        self.model.snapshot_id = 'S'
        current = gap_drafts.save(self.model, dict(self.body, requestId='f'*32))
        gap_drafts.save(self.model, dict(self.body, draftId=old['draftId'], expectedRevision=1,
            requestId='e'*32, replacement='changed'))
        self.assertCountEqual(gap_drafts.review_choices(self.model, gap),
            [current['draftId'] + ':1', old['draftId'] + ':2'])
        self.assertEqual(gap_drafts.review_choices(self.model, dict(gap, expectationRefs=['other'])), [])

    def test_stale_or_unresolved_never_creates_workspace(self):
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, dict(self.body, expectedSnapshotId='old'))
        with self.assertRaises(ValueError):
            gap_drafts.save(self.model, dict(self.body, anchorId='missing'))
        self.assertFalse((self.model.root / '.sael-workbench').exists())

    def test_review_link_rechecks_source_anchor_even_with_same_snapshot(self):
        gap = dict(caseRefs=['C'], expectationRefs=['E'], sourceAnchorRefs=['A'], interactionDigest='D')
        draft = gap_drafts.save(self.model, self.body)
        ref = draft['draftId'] + ':1'
        self.assertEqual(gap_drafts.review_reference(self.model, gap, ref), draft)
        self.ctx['anchors']['A'] = dict(text='changed', textDigest='new')
        with self.assertRaisesRegex(gap_drafts.DraftConflict, 'Source anchor changed'):
            gap_drafts.review_reference(self.model, gap, ref)
        self.assertEqual(gap_drafts.review_choices(self.model, gap), [])

    @patch.object(gap_drafts, 'gap_candidates', return_value=[dict(id='GAP-1', expectationRefs=['E'], sourceAnchorRefs=['A'])])
    def test_review_export_requires_current_revision_and_source(self, _gaps):
        first = gap_drafts.save(self.model, self.body)
        packet = gap_drafts.export_review(self.model, 'C', 'E', first['draftId'], 1)
        self.assertEqual(packet['status'], 'draft')
        self.assertEqual(packet['diffScope'], 'anchor-snippet')
        self.assertEqual(packet['impact']['gapRefs'], ['GAP-1'])
        self.assertEqual(packet['impact']['impactType'], 'candidate')
        self.assertEqual(packet['impact']['executed'], 'not_assessed')
        self.assertIn('-original\n', packet['unifiedDiff'])
        self.assertIn('+new text\n', packet['unifiedDiff'])
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.export_review(self.model, 'C', 'E', first['draftId'], 2)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.export_review(self.model, 'other', 'E', first['draftId'], 1)
        self.ctx['anchors']['A'] = dict(text='changed', textDigest='new')
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.export_review(self.model, 'C', 'E', first['draftId'], 1)

    @patch.object(gap_drafts, 'gap_candidates', return_value=[dict(id='GAP-1', expectationRefs=['E'], sourceAnchorRefs=['A'])])
    def test_one_expectation_fix_shows_impact_on_several_obligations_and_patterns(self, _gaps):
        # GREV-AT-05
        req = lambda: dict(kind='Requirement', sourceAnchors=['A'])
        self.model.records = {
            'R1': req(), 'R2': req(), 'R9': dict(kind='Requirement', sourceAnchors=['Z']),
            'OB1': dict(kind='VerificationObligation', requirementId='R1'),
            'OB2': dict(kind='VerificationObligation', requirementId='R2'),
            'OB9': dict(kind='VerificationObligation', requirementId='R9'),
            'VP1': dict(kind='VerificationPattern', requirements=['R1']),
            'VP2': dict(kind='VerificationPattern', requirements=['R2']),
        }
        self.model.reviews = {}
        first = gap_drafts.save(self.model, self.body)
        impact = gap_drafts.export_review(self.model, 'C', 'E', first['draftId'], 1)['impact']
        self.assertEqual(impact['requirements'], dict(ids=['R1', 'R2'], total=2, nextOffset=None))
        self.assertEqual(impact['obligations'], dict(ids=['OB1', 'OB2'], total=2, nextOffset=None))
        self.assertEqual(impact['patterns'], dict(ids=['VP1', 'VP2'], total=2, nextOffset=None))
        self.assertEqual(impact['linkBasis']['requirements'], 'direct_anchor')
        self.assertEqual(impact['linkBasis']['obligations'], 'via_requirement')
        self.assertEqual((impact['rtl']['status'], impact['verification']['status']), ('no_link', 'no_link'))
        self.assertEqual(impact['executed'], 'not_assessed')

    @patch.object(gap_drafts, 'gap_candidates', return_value=[dict(id='GAP-1', expectationRefs=['E'], sourceAnchorRefs=['A'])])
    def test_impact_lists_target_case_operations_as_direct_and_leaves_diagram_timing_open(self, _gaps):
        first = gap_drafts.save(self.model, self.body)
        with patch.object(gap_drafts, 'case_operations', return_value=['OP2', 'OP1']):
            impact = gap_drafts.export_review(self.model, 'C', 'E', first['draftId'], 1)['impact']
        self.assertEqual(impact['operations'], dict(ids=['OP2', 'OP1'], total=2, basis='direct_case'))
        self.assertEqual(impact['linkBasis']['operations'], 'direct_case')
        self.assertEqual(impact['unassessed'], ['diagram', 'timing'])

    def test_case_operations_are_empty_for_unknown_case(self):
        self.operations_patch.stop()
        data = dict(profileId='default')
        cases = {'C': dict(occurrences=[dict(operationId='OP1'), dict(operationId='OP1')])}
        with patch.object(gap_drafts, 'load_interaction', return_value=(data, cases, {}, 'D')):
            self.assertEqual(gap_drafts.case_operations(self.model, 'C'), ['OP1'])
            self.assertEqual(gap_drafts.case_operations(self.model, 'unknown'), [])

    @patch.object(gap_drafts, 'gap_candidates', return_value=[dict(id='GAP-1', expectationRefs=['E'], sourceAnchorRefs=['A'])])
    def test_mixed_approved_and_unlinked_requirements_stay_visible_per_requirement(self, _gaps):
        # GREV-AT-05 / GREV-D05: an approved RTL link on R1 must not hide R2's missing RTL or verification.
        req = lambda: dict(kind='Requirement', sourceAnchors=['A'])
        self.model.records = {
            'R1': req(), 'R2': req(),
            'IMPL1': dict(kind='Trace', relation='implemented_by', **{'from': {'id': 'R1'}}),
            'IMPL_REJ': dict(kind='Trace', relation='implemented_by', **{'from': {'id': 'R2'}}),
            'VP2': dict(kind='VerificationPattern', requirements=['R2']),
            'VER2': dict(kind='Trace', relation='verified_by', **{'from': {'id': 'VP2'}}),
        }
        self.model.reviews = {'IMPL1': dict(decision='approved'), 'IMPL_REJ': dict(decision='rejected')}
        first = gap_drafts.save(self.model, self.body)
        impact = gap_drafts.export_review(self.model, 'C', 'E', first['draftId'], 1)['impact']
        self.assertEqual(impact['rtl']['status'], 'candidate_only')
        self.assertEqual(impact['rtl']['byRequirement'], {'R1': 'candidate_only', 'R2': 'no_link'})
        self.assertEqual(impact['rtl']['unapprovedRequirementCount'], 2)
        self.assertEqual(impact['verification']['byRequirement'], {'R1': 'no_link', 'R2': 'candidate_only'})
        self.assertEqual(impact['verification']['unapprovedRequirementCount'], 2)
        self.assertEqual(impact['executed'], 'not_assessed')
        work = {item['requirementId']: item for item in impact['remainingWork']['items']}
        self.assertEqual(work['R1']['rtl'], 'resolve_link')
        self.assertEqual(work['R2']['rtl'], 'resolve_link')
        self.assertEqual(work['R2']['verification'], 'resolve_link')
        self.assertEqual(work['R2']['patterns'], ['VP2'])
        self.assertEqual(work['R1']['execution'], 'not_assessed')
        recheck = gap_drafts.recheck(self.model, 'C', 'E', first['draftId'], 1, 'd4' * 16, 'mixed check')
        self.assertEqual(recheck['impact']['rtl']['unapprovedRequirementCount'], 2)

    @patch.object(gap_drafts, 'gap_candidates', return_value=[dict(id='GAP-1', expectationRefs=['E'], sourceAnchorRefs=['A'])])
    def test_recheck_records_current_and_stale_without_touching_source(self, _gaps):
        source = self.model.root / 'spec.md'
        source.write_text('original', encoding='utf-8')
        before = source.read_bytes()
        first = gap_drafts.save(self.model, self.body)
        args = (self.model, 'C', 'E', first['draftId'], 1)
        ok = gap_drafts.recheck(*args, 'a1' * 16, 'checked')
        self.assertEqual((ok['outcome'], ok['gapResolved']), ('current', False))
        self.assertEqual(ok['impact']['gapRefs'], ['GAP-1'])
        self.assertEqual(gap_drafts.recheck(*args, 'a1' * 16, 'checked'), ok)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.recheck(*args, 'a1' * 16, 'other reason')
        snapshot = self.model.snapshot_id
        self.model.snapshot_id = 'new-snapshot'
        try:
            with self.assertRaises(gap_drafts.DraftConflict):
                gap_drafts.recheck(*args, 'a1' * 16, 'checked')
        finally:
            self.model.snapshot_id = snapshot
        self.ctx['anchors']['A'] = dict(text='changed', textDigest='new')
        stale = gap_drafts.recheck(*args, 'b2' * 16, 'after source change')
        self.assertEqual((stale['outcome'], stale['impact']), ('stale', None))
        self.assertIn('Source anchor changed', stale['conflict'])
        self.assertEqual([r['outcome'] for r in gap_drafts.list_rechecks(self.model, first['draftId'])],
                         ['stale', 'current'])
        with self.assertRaises(ValueError):
            gap_drafts.recheck(self.model, 'C', 'E', first['draftId'], 9, 'c3' * 16, 'x')
        with self.assertRaises(ValueError):
            gap_drafts.recheck(*args, 'bad', 'x')
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual(gap_drafts.list_rechecks(self.model, 'GDR-' + 'B' * 32), [])

    @patch.object(gap_drafts, 'gap_candidates', return_value=[dict(id='GAP-1', expectationRefs=['E'], sourceAnchorRefs=['A'])])
    def test_stale_recheck_evaluates_the_same_anchor_on_the_new_snapshot(self, _gaps):
        first = gap_drafts.save(self.model, self.body)
        self.ctx.update(snapshotId='S2', previewDigest='D2')
        self.model.snapshot_id = 'S2'
        stale = gap_drafts.recheck(self.model, 'C', 'E', first['draftId'], 1, 'e5' * 16, 'after snapshot change')
        self.assertEqual((stale['outcome'], stale['impact']), ('stale', None))
        self.assertEqual((stale['currentImpact']['gapRefs'], stale['currentImpact']['impactType']), (['GAP-1'], 'candidate'))
        self.ctx['anchors'].pop('A')
        gone = gap_drafts.recheck(self.model, 'C', 'E', first['draftId'], 1, 'e6' * 16, 'anchor removed')
        self.assertIsNone(gone['currentImpact'])

    def test_proposal_keeps_undecided_values_as_tbd_and_rejects_unknown_fields(self):
        draft = gap_drafts.save(self.model, dict(self.body, proposal=dict(condition='full で書込可', affectedCases=['C2'])))
        self.assertEqual(draft['proposal'], dict(condition='full で書込可', expectation='TBD', timing='TBD',
                                                 exception='TBD', affectedCases=['C2']))
        with self.assertRaises(ValueError):
            gap_drafts.save(self.model, dict(self.body, requestId='d' * 32, proposal=dict(timing='t', extra='x')))

    def test_concurrent_revision_has_one_winner(self):
        first = gap_drafts.save(self.model, self.body)
        def update(token):
            try:
                return gap_drafts.save(self.model, dict(self.body, draftId=first['draftId'],
                    expectedRevision=1, requestId=token))['revision']
            except gap_drafts.DraftConflict:
                return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(update, ['b'*32, 'c'*32]), [2, 'conflict'])

    @patch.object(gap_drafts, 'gap_candidates', return_value=[])
    def test_bundle_rejects_overlap_duplicates_and_stale_revisions(self, _gaps):
        self.ctx['anchors']['A'].update(artifact='FILE', span=dict(startLine=1, startColumn=1, endLine=2, endColumn=1))
        self.ctx['anchors']['B'] = dict(self.ctx['anchors']['A'], span=dict(startLine=2, startColumn=1, endLine=3, endColumn=1))
        self.ctx['anchors']['C'] = dict(self.ctx['anchors']['A'])
        entries = []
        for anchor, token in [('A', 'a'), ('B', 'b'), ('C', 'c')]:
            draft = gap_drafts.save(self.model, dict(self.body, anchorId=anchor, requestId=token*32))
            entries.append(dict(caseId='C', expectationId='E', draftId=draft['draftId'], revision=1))
        first, _ = gap_drafts.current_draft(self.model, 'C', 'E', entries[0]['draftId'], 1)
        conflicts = gap_drafts.overlapping_drafts(self.model, first)
        self.assertEqual((conflicts['status'], conflicts['total']), ('overlap', 1))
        self.assertEqual(conflicts['items'][0]['draftId'], entries[2]['draftId'])
        with patch('gap_workbench.downstream', return_value=dict(requirements=[], obligations=[], patterns=[],
                rtl=dict(status='unknown', targets=[], targetCount=0, byRequirement={}),
                verification=dict(status='unknown', targets=[], targetCount=0, byRequirement={}))):
            _gaps.reset_mock()
            bundle = gap_drafts.export_bundle(self.model, entries[:2])
            self.assertEqual(len(bundle['packets']), 2)
            _gaps.assert_called_once_with(self.model, case_id='C')
            with self.assertRaises(gap_drafts.DraftConflict):
                gap_drafts.export_bundle(self.model, [entries[0], entries[2]])
            with self.assertRaises(gap_drafts.DraftConflict):
                gap_drafts.export_bundle(self.model, [dict(entries[0], revision=2)])
        with self.assertRaises(ValueError):
            gap_drafts.export_bundle(self.model, [entries[0], entries[0]])
        with self.assertRaises(ValueError):
            gap_drafts.export_bundle(self.model, [])

    def test_rebase_requires_explicit_confirmation_and_keeps_history(self):
        first = gap_drafts.save(self.model, self.body)
        self.ctx.update(snapshotId='S2', previewDigest='D2')
        self.model.snapshot_id = 'S2'
        update = dict(self.body, expectedSnapshotId='S2', previewDigest='D2', draftId=first['draftId'],
                      expectedRevision=1, requestId='b'*32)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, update)
        second = gap_drafts.save(self.model, dict(update, rebase=True))
        self.assertEqual((second['revision'], second['rebasedFromRevision']), (2, 1))
        from contextlib import closing
        with closing(gap_drafts._connect_read(gap_drafts._path(self.model.root))) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM draft_revision').fetchone()[0], 2)

    def test_history_and_draft_pagination_are_scoped(self):
        first = gap_drafts.save(self.model, self.body)
        for revision in range(1, 22):
            gap_drafts.save(self.model, dict(self.body, draftId=first['draftId'],
                expectedRevision=revision, requestId=f'{revision:032x}'))
        for index in range(1, 22):
            gap_drafts.save(self.model, dict(self.body, requestId=f'{index+100:032x}'))
        page, cursor = gap_drafts.draft_history(self.model, 'C', 'E', first['draftId'])
        self.assertEqual([r['revision'] for r in page], list(range(22, 2, -1)))
        tail, end = gap_drafts.draft_history(self.model, 'C', 'E', first['draftId'], cursor)
        self.assertEqual([r['revision'] for r in tail], [2, 1])
        self.assertIsNone(end)
        self.assertEqual(gap_drafts.draft_history(self.model, 'OTHER', 'E', first['draftId']), ([], None))
        a, count = gap_drafts.list_drafts(self.model, 'C', 'E')
        b, _ = gap_drafts.list_drafts(self.model, 'C', 'E', 20)
        self.assertEqual((len(a), len(b), count), (20, 2, 22))
        self.assertEqual(len({r['draftId'] for r in a+b}), 22)


    def test_request_and_revision_match_openapi_contract(self):
        import json
        from jsonschema import Draft202012Validator
        api = json.loads((Path(__file__).resolve().parents[2] / 'contracts/api/openapi.json').read_text(encoding='utf8'))
        operation = api['paths']['/api/v1/gap-drafts']
        def validator(schema):
            return Draft202012Validator(dict(schema, components=api['components']))
        request = validator(operation['post']['requestBody']['content']['application/json']['schema'])
        revision = validator({'$ref': '#/components/schemas/GapDraftRevision'})
        history = validator(operation['get']['responses']['200']['content']['application/json']['schema'])
        self.ctx['anchors']['A'].update(artifact='ART-SPEC', artifactHash='h',
            span=dict(startLine=1, startColumn=1, endLine=1, endColumn=9))
        self.assertTrue(request.is_valid(self.body))
        first = gap_drafts.save(self.model, self.body)
        self.assertTrue(revision.is_valid(first), list(revision.iter_errors(first)))
        update = dict(self.body, draftId=first['draftId'], expectedRevision=1, requestId='b'*32, rebase=False)
        self.assertTrue(request.is_valid(update))
        second = gap_drafts.save(self.model, update)
        page, cursor = gap_drafts.draft_history(self.model, 'C', 'E', first['draftId'])
        self.assertTrue(history.is_valid(dict(history=page, nextBefore=cursor)))
        self.assertEqual([r['revision'] for r in page], [second['revision'], first['revision']])
        # The contract rejects what save() rejects.
        for bad in (dict(self.body, extra=1), {k: v for k, v in self.body.items() if k != 'reason'},
                    dict(self.body, requestId='A'*32), dict(self.body, draftId='GDR-1'),
                    dict(self.body, reason=''), dict(self.body, expectedRevision=-1)):
            with self.subTest(bad=sorted(set(bad) ^ set(self.body)) or bad):
                self.assertFalse(request.is_valid(bad))
                with self.assertRaises(ValueError):
                    gap_drafts.save(self.model, dict(bad, requestId=bad.get('requestId', 'c'*32)))
        self.assertFalse(revision.is_valid(dict(first, status='approved')))


if __name__ == '__main__':
    unittest.main()
