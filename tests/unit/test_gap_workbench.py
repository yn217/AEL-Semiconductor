from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gap_workbench
import gap_drafts
from gap_policy_fixture import install_gap_policy
from gap_review import GapConflict


class GapWorkbenchTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.model = SimpleNamespace(root=Path(self.temp.name).resolve(), snapshot_id='S', profile='P',
            resolved={'A'}, records={'A': {'kind': 'Anchor', 'artifact': 'SPEC'},
                                     'SPEC': dict(kind='Artifact', artifactKind='spec', profiles=['P'])},
            anchor_spans={'A': dict(startLine=1, startColumn=1, endLine=1, endColumn=2)})
        install_gap_policy(self.model.root)
        self.gap = dict(id='GAP-1234567890ABCDEF', code='unresolved_basis', caseRefs=['C'],
            expectationRefs=['E'], sourceAnchorRefs=['A'], snapshotId='S', profileId='P')
        p = patch.object(gap_workbench, 'gap_candidates', side_effect=lambda _: [self.gap])
        p.start()
        self.addCleanup(p.stop)

    def body(self, view):
        return dict(id='GA-'+'A'*32, gapId=self.gap['id'], expectedRevision=view['state']['revision'],
            expectedDigest=view['state']['digest'], previousActionId=view['state']['head'],
            snapshotId='S', profileId='P', action='confirm', reason='Inspected source',
            relatedRefs=[], actorId='reviewer', limitedScopeAcknowledged=True, confirmedByUser=True)

    def test_archived_gap_with_missing_case_remains_visible_without_recheck_or_resolution(self):
        gap_workbench.submit(self.model, self.body(gap_workbench.view(self.model, self.gap['id'])))
        with patch.object(gap_workbench, 'gap_candidates', return_value=[]), patch.object(
                gap_workbench, 'load_interaction', return_value=({}, {}, {}, 'new-preview')):
            archived = gap_workbench.archived_gaps(self.model, [])
            view = gap_workbench.view(self.model, self.gap['id'])
            self.assertEqual(view['state']['review'], 'stale')
            self.assertFalse(view['recheck']['available'])
            self.assertIsNone(view['recheck']['diagnosticPresent'])
            self.assertEqual(view['actions'], [])
            self.assertEqual(gap_workbench.review_states(self.model, archived)[self.gap['id']]['review'], 'stale')
            self.assertEqual(gap_workbench.review_counts(self.model, archived)['confirmed'], 0)

    def test_indexed_downstream_matches_scan_for_shared_and_filtered_links(self):
        rows = [dict(id='R1', kind='Requirement', sourceAnchors=['A', 'B']),
                dict(id='R2', kind='Requirement', sourceAnchors=['A'], profiles=['other']),
                dict(id='O1', kind='VerificationObligation', requirementId='R1'),
                dict(id='P1', kind='VerificationPattern', requirements=['R1']),
                dict(id='T1', kind='Trace', relation='implemented_by', **{'from': {'id': 'R1'}},
                     anchors=[dict(anchorId='A')]),
                dict(id='T2', kind='Trace', relation='verified_by', **{'from': {'id': 'P1'}}, anchors=[]),
                dict(id='T3', kind='Trace', relation='implemented_by', **{'from': {'id': 'R1'}}, anchors=[])]
        self.model.records.update({r['id']: r for r in rows})
        self.model.reviews = {'T1': dict(decision='approved'), 'T3': dict(decision='rejected')}
        self.model.valid_traces = {'T1', 'T2', 'T3'}
        index = gap_workbench.DownstreamIndex(self.model)
        for anchors in (['A'], ['B'], ['A', 'B'], ['missing']):
            gap = dict(sourceAnchorRefs=anchors)
            self.assertEqual(gap_workbench.downstream(self.model, gap, index),
                             gap_workbench.downstream(self.model, gap))

    def test_review_and_replay_are_local_and_counted(self):
        view = gap_workbench.view(self.model, self.gap['id'])
        self.assertFalse((self.model.root / '.sael-workbench').exists())
        body = self.body(view)
        with self.assertRaises(ValueError):
            gap_workbench.submit(self.model, dict(body, confirmedByUser=False))
        result = gap_workbench.submit(self.model, body)
        self.assertTrue(result['applied'])
        self.assertEqual(gap_workbench.submit(self.model, body), result)
        self.assertEqual(gap_workbench.review_counts(self.model, [self.gap])['confirmed'], 1)
        with self.assertRaises(GapConflict):
            gap_workbench.submit(self.model, dict(body, id='GA-'+'B'*32))

    def test_invalid_first_transition_does_not_register_a_gap(self):
        view = gap_workbench.view(self.model, self.gap['id'])
        body = self.body(view)
        with self.assertRaisesRegex(ValueError, 'Related evidence or scope required'):
            gap_workbench.submit(self.model, dict(body, action='request_input'))
        journal = gap_workbench._journal(self.model.root)
        with self.assertRaises(KeyError):
            journal.read(self.gap['id'])
        with self.assertRaises(KeyError):
            journal.basis(self.gap['id'], 1)
        self.assertTrue(gap_workbench.submit(self.model, body)['applied'])

    def test_view_shows_basis_and_rtl_only_confirmation_is_refused(self):
        view = gap_workbench.view(self.model, self.gap['id'])
        self.assertEqual((view['basis']['provenance'], view['basis']['approvable']), ('specification', True))
        self.model.records['RTL'] = dict(kind='Artifact', artifactKind='rtl', profiles=['P'])
        self.model.records['R'] = {'kind': 'Anchor', 'artifact': 'RTL'}
        self.model.resolved.add('R')
        self.model.anchor_spans['R'] = dict(startLine=1, startColumn=1, endLine=1, endColumn=2)
        self.gap['sourceAnchorRefs'] = ['R']
        view = gap_workbench.view(self.model, self.gap['id'])
        self.assertEqual((view['basis']['provenance'], view['basis']['reason']), ('implementation', 'rtl_only'))
        self.assertNotIn('confirm', view['actions'])
        self.assertIn('request_input', view['actions'])
        with self.assertRaisesRegex(ValueError, 'rtl_only'):
            gap_workbench.submit(self.model, self.body(view))
        self.assertEqual(gap_workbench.review_counts(self.model, [self.gap])['confirmed'], 0)
        self.assertEqual(gap_workbench.view(self.model, self.gap['id'])['state']['review'], 'candidate')

    def test_mixed_spec_and_rtl_evidence_can_confirm(self):
        self.model.records['RTL'] = dict(kind='Artifact', artifactKind='rtl', profiles=['P'])
        self.model.records['R'] = {'kind': 'Anchor', 'artifact': 'RTL'}
        self.model.resolved.add('R')
        self.model.anchor_spans['R'] = dict(startLine=1, startColumn=1, endLine=1, endColumn=2)
        self.gap['sourceAnchorRefs'] = ['A', 'R']
        view = gap_workbench.view(self.model, self.gap['id'])
        self.assertEqual(view['basis']['provenance'], 'mixed')
        self.assertTrue(gap_workbench.submit(self.model, self.body(view))['applied'])

    def test_unfetched_specification_anchor_cannot_confirm(self):
        self.model.resolved.discard('A')
        view = gap_workbench.view(self.model, self.gap['id'])
        self.assertEqual(view['basis']['unfetchedEvidence'], ['A'])
        self.assertNotIn('confirm', view['actions'])
        with self.assertRaisesRegex(ValueError, 'not_fetched'):
            gap_workbench.submit(self.model, self.body(view))

    def test_rejection_requires_current_specification_counterevidence(self):
        self.model.records['SPEC'] = dict(kind='Artifact', artifactKind='spec', profiles=['P'])
        body = dict(self.body(gap_workbench.view(self.model, self.gap['id'])),
                    action='reject', relatedRefs=['C'])
        with self.assertRaises(ValueError):
            gap_workbench.submit(self.model, body)
        self.assertFalse((self.model.root / '.sael-workbench').exists())
        result = gap_workbench.submit(self.model, dict(body, relatedRefs=['A']))
        self.assertEqual(result['state']['review'], 'rejected')

    def test_changed_basis_requires_explicit_reassessment(self):
        view = gap_workbench.view(self.model, self.gap['id'])
        gap_workbench.submit(self.model, self.body(view))
        self.gap['snapshotId'] = 'S2'
        self.model.snapshot_id = 'S2'
        stale = gap_workbench.view(self.model, self.gap['id'])
        self.assertEqual(stale['state']['review'], 'stale')
        self.assertEqual(gap_workbench.review_counts(self.model, [self.gap])['confirmed'], 0)
        body = dict(self.body(stale), id='GA-'+'B'*32, snapshotId='S2', action='reassess',
                    expectedCurrentDigest=stale['currentDigest'])
        result = gap_workbench.submit(self.model, body)
        self.assertEqual((result['state']['revision'], result['state']['review']), (2, 'candidate'))
        self.assertEqual(gap_workbench.submit(self.model, body), result)

    def test_risk_acceptance_and_reopen_are_not_resolution(self):
        initial = gap_workbench.view(self.model, self.gap['id'])
        gap_workbench.submit(self.model, self.body(initial))
        confirmed = gap_workbench.view(self.model, self.gap['id'])
        self.assertIn('accept_risk', confirmed['actions'])
        risk = dict(self.body(confirmed), id='GA-'+'B'*32, action='accept_risk',
                    reason='Reviewed residual risk')
        gap_workbench.submit(self.model, risk)
        accepted = gap_workbench.view(self.model, self.gap['id'])
        self.assertEqual(accepted['actions'], ['reopen'])
        counts = gap_workbench.review_counts(self.model, [self.gap])
        self.assertEqual((counts['acceptedRisk'], counts['resolved']), (1, 0))
        gap_workbench.submit(self.model, dict(self.body(accepted), id='GA-'+'C'*32, action='reopen'))
        self.assertEqual(gap_workbench.review_counts(self.model, [self.gap])['acceptedRisk'], 0)
        with self.assertRaises(ValueError):
            gap_workbench.submit(self.model, dict(self.body(initial), id='GA-'+'D'*32, action='accept_risk'))

    def test_resolution_requires_current_cleared_diagnostic(self):
        self.gap.update(code='missing_value')
        initial = gap_workbench.view(self.model, self.gap['id'])
        gap_workbench.submit(self.model, self.body(initial))
        expectation = dict(id='E', stepRef='S0', phase='sample', observable='q',
                           value=None, sourceAnchorRefs=['A'])
        cases = {'C': dict(expectations=[expectation])}
        with patch.object(gap_workbench, 'gap_candidates', return_value=[]), patch.object(
                gap_workbench, 'load_interaction', side_effect=lambda _: ({}, cases, {}, 'preview')):
            self.assertEqual(len(gap_workbench.archived_gaps(self.model, [])), 1)
            archived = gap_workbench.view(self.model, self.gap['id'])
            self.assertTrue(archived['recheck']['diagnosticPresent'])
            recheck = dict(self.body(archived), id='GA-'+'B'*32, action='recheck',
                           expectedCurrentDigest=archived['recheck']['digest'])
            gap_workbench.submit(self.model, recheck)
            with self.assertRaises(GapConflict):
                gap_workbench.submit(self.model, dict(recheck, id='GA-'+'C'*32, action='resolve'))
            expectation['value'] = '1'
            cleared = gap_workbench.view(self.model, self.gap['id'])
            self.assertNotIn('resolve', cleared['actions'])
            fresh = dict(self.body(cleared), id='GA-'+'D'*32, action='recheck',
                         expectedCurrentDigest=cleared['recheck']['digest'])
            gap_workbench.submit(self.model, fresh)
            ready = gap_workbench.view(self.model, self.gap['id'])
            self.assertIn('resolve', ready['actions'])
            gap_workbench.submit(self.model, dict(self.body(ready), id='GA-'+'E'*32, action='resolve',
                expectedCurrentDigest=ready['recheck']['digest']))
            archived_rows = gap_workbench.archived_gaps(self.model, [])
            self.assertEqual(gap_workbench.review_counts(self.model, archived_rows)['resolved'], 1)
            # If the current diagnostics contain the gap again, the historical
            # resolution cannot contribute to the current resolved count.
            self.assertEqual(gap_workbench.review_counts(self.model, [self.gap])['resolved'], 0)
            self.model.snapshot_id = 'S2'
            self.assertEqual(gap_workbench.review_counts(self.model, archived_rows)['resolved'], 0)
            historical = gap_workbench.view(self.model, self.gap['id'])
            self.assertEqual(historical['state']['review'], 'stale')
            self.assertEqual(historical['actions'], ['reopen'])

    def test_sequence_gap_recheck_uses_same_timing_diagnostic_as_discovery(self):
        gap = dict(self.gap, code='discontinuous_literals', expectationRefs=['E1', 'E2'])
        expectations = [dict(id='E1', stepRef='S0', phase='post', observable='q', value='0',
                             sourceAnchorRefs=['A']),
                        dict(id='E2', stepRef='S1', phase='pre', observable='q', value='1',
                             sourceAnchorRefs=['A'])]
        case = dict(expectations=expectations, steps=[dict(id='S0', domainRef='clk', edge=0),
                                                     dict(id='S1', domainRef='clk', edge=1)])
        with patch.object(gap_workbench, 'load_interaction', return_value=({}, {'C': case}, {}, 'preview')):
            _, present = gap_workbench.evaluate_basis(self.model, gap)
            self.assertTrue(present)
            expectations[1]['value'] = '0'
            _, present = gap_workbench.evaluate_basis(self.model, gap)
            self.assertFalse(present)
            del case['steps']
            with self.assertRaises(GapConflict):
                gap_workbench.evaluate_basis(self.model, gap)

    def test_list_review_state_marks_changed_basis_stale(self):
        gap_workbench.submit(self.model, self.body(gap_workbench.view(self.model, self.gap['id'])))
        self.assertEqual(gap_workbench.review_states(self.model, [self.gap])[self.gap['id']]['review'], 'confirmed')
        self.gap['snapshotId'] = 'S2'
        self.assertEqual(gap_workbench.review_states(self.model, [self.gap])[self.gap['id']]['review'], 'stale')
        self.assertEqual(gap_workbench.view(self.model, self.gap['id'])['state']['review'], 'stale')

    def test_resolve_from_superseded_snapshot_or_recheck_is_refused(self):
        self.gap.update(code='missing_value')
        initial = gap_workbench.view(self.model, self.gap['id'])
        gap_workbench.submit(self.model, self.body(initial))
        expectation = dict(id='E', stepRef='S0', phase='sample', observable='q',
                           value=None, sourceAnchorRefs=['A'])
        cases = {'C': dict(expectations=[expectation])}
        patches = [patch.object(gap_workbench, 'gap_candidates', return_value=[]), patch.object(
            gap_workbench, 'load_interaction', side_effect=lambda _: ({}, cases, {}, 'preview'))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        archived = gap_workbench.view(self.model, self.gap['id'])
        gap_workbench.submit(self.model, dict(self.body(archived), id='GA-'+'B'*32, action='recheck',
                             expectedCurrentDigest=archived['recheck']['digest']))
        expectation['value'] = '1'
        cleared = gap_workbench.view(self.model, self.gap['id'])
        gap_workbench.submit(self.model, dict(self.body(cleared), id='GA-'+'C'*32, action='recheck',
                             expectedCurrentDigest=cleared['recheck']['digest']))
        ready = gap_workbench.view(self.model, self.gap['id'])
        self.assertIn('resolve', ready['actions'])
        stale_body = dict(self.body(ready), id='GA-'+'F'*32, action='resolve',
                          expectedCurrentDigest=ready['recheck']['digest'])
        self.model.snapshot_id = 'S2'
        journal_path = gap_workbench._journal(self.model.root).path
        before = journal_path.read_bytes()
        with self.assertRaises(GapConflict):
            gap_workbench.submit(self.model, stale_body)
        with self.assertRaises(GapConflict):
            gap_workbench.submit(self.model, dict(stale_body, snapshotId='S2'))
        self.assertEqual(journal_path.read_bytes(), before)
        self.assertEqual(gap_workbench.view(self.model, self.gap['id'])['actions'], ['recheck'])
        fresh = gap_workbench.view(self.model, self.gap['id'])
        gap_workbench.submit(self.model, dict(self.body(fresh), snapshotId='S2', id='GA-'+'D'*32, action='recheck',
                             expectedCurrentDigest=fresh['recheck']['digest']))
        renewed = gap_workbench.view(self.model, self.gap['id'])
        self.assertIn('resolve', renewed['actions'])
        result = gap_workbench.submit(self.model, dict(self.body(renewed), snapshotId='S2', id='GA-'+'E'*32,
                                      action='resolve', expectedCurrentDigest=renewed['recheck']['digest']))
        self.assertTrue(result['applied'])

    def test_resolved_archived_gap_keeps_unlinked_rtl_and_verification_unaddressed(self):
        self.gap.update(code='missing_value')
        self.model.records['R'] = dict(kind='Requirement', sourceAnchors=['A'])
        gap_workbench.submit(self.model, self.body(gap_workbench.view(self.model, self.gap['id'])))
        expectation = dict(id='E', stepRef='S0', phase='sample', observable='q', value='1', sourceAnchorRefs=['A'])
        cases = {'C': dict(expectations=[expectation])}
        with patch.object(gap_workbench, 'gap_candidates', return_value=[]), patch.object(
                gap_workbench, 'load_interaction', side_effect=lambda _: ({}, cases, {}, 'preview')):
            for identity, action in (('B', 'recheck'), ('C', 'resolve')):
                view = gap_workbench.view(self.model, self.gap['id'])
                gap_workbench.submit(self.model, dict(self.body(view), id='GA-' + identity * 32, action=action,
                                                      expectedCurrentDigest=view['recheck']['digest']))
            resolved = gap_workbench.view(self.model, self.gap['id'])
            self.assertEqual((resolved['gap']['archived'], resolved['state']['disposition']), (True, 'resolved'))
            down = resolved['downstream']
            self.assertEqual((down['requirements'], down['rtl']['status'], down['verification']['status'], down['executed']),
                             (['R'], 'no_link', 'no_link', 'not_assessed'))
            self.model.records['T'] = dict(kind='Trace', relation='implemented_by', **{'from': {'id': 'R'}})
            again = gap_workbench.view(self.model, self.gap['id'])['downstream']
            self.assertEqual((again['rtl']['status'], again['verification']['status']), ('candidate_only', 'no_link'))

    def test_downstream_approval_for_one_requirement_does_not_cover_others(self):
        rows = [dict(id='R1', kind='Requirement', sourceAnchors=['A']),
                dict(id='R2', kind='Requirement', sourceAnchors=['A']),
                dict(id='O1', kind='VerificationObligation', requirementId='R1', acceptanceId='A1', applicability='applicable'),
                dict(id='O2', kind='VerificationObligation', requirementId='R2', acceptanceId='A2', applicability='applicable'),
                dict(id='RTL', kind='Artifact', artifactKind='rtl'),
                dict(id='P1', kind='VerificationPattern', requirements=['R1'],
                     expected=[dict(id='CP1', obligationRefs=['O1'])]),
                dict(id='T1', kind='Trace', relation='implemented_by', anchors=[],
                     to={'id': 'RTL'}, **{'from': {'id': 'R1', 'fieldId': 'A1'}}),
                dict(id='T2', kind='Trace', relation='verified_by', anchors=[],
                     to={'id': 'P1', 'fieldId': 'CP1'}, **{'from': {'id': 'R1', 'fieldId': 'A1'}})]
        self.model.records.update({r['id']: r for r in rows})
        self.model.reviews = {key: dict(decision='approved') for key in ('T1', 'T2')}
        self.model.valid_traces = {'T1', 'T2'}
        down = gap_workbench.downstream(self.model, self.gap)
        for name in ('rtl', 'verification'):
            self.assertEqual(down[name]['status'], 'partial')
            self.assertEqual(down[name]['byRequirement'], {'R1': 'approved', 'R2': 'no_link'})
        self.assertEqual(down['executed'], 'not_assessed')

    def test_evaluation_shares_preview_and_case_diagnostics(self):
        expectation = dict(id='E', stepRef='S0', phase='sample', observable='q',
                           value=None, sourceAnchorRefs=['A'])
        cases = {'C': dict(expectations=[expectation])}
        with (
            patch.object(gap_workbench, 'load_interaction', return_value=({}, cases, {}, 'preview')) as load,
            patch.object(gap_workbench, 'interaction_diagnostics',
                         wraps=gap_workbench.interaction_diagnostics) as diagnostics,
        ):
            evaluation = gap_workbench.GapEvaluation(self.model)
            first = dict(self.gap, code='missing_value')
            second = dict(self.gap, code='missing_basis')
            self.assertTrue(evaluation.evaluate(first)[1])
            self.assertFalse(evaluation.evaluate(second)[1])
            for _ in range(100):
                self.assertTrue(evaluation.evaluate(first)[1])
            self.assertEqual(load.call_count, 1)
            self.assertEqual(diagnostics.call_count, 1)

    def test_local_draft_must_match_current_gap_and_revision(self):
        self.gap['interactionDigest'] = 'D'
        ctx = dict(snapshotId='S', profileId='P', previewDigest='D',
                   anchors={'A': dict(text='old', textDigest='hash')})
        context_patch = patch.object(gap_drafts, 'context', return_value=ctx)
        context_patch.start()
        self.addCleanup(context_patch.stop)
        draft = gap_drafts.save(self.model, dict(expectedSnapshotId='S', profileId='P',
            previewDigest='D', caseId='C', expectationId='E', anchorId='A', draftId=None,
            expectedRevision=0, requestId='a'*32, replacement='new', reason='reason'))
        initial = gap_workbench.view(self.model, self.gap['id'])
        gap_workbench.submit(self.model, self.body(initial))
        confirmed = gap_workbench.view(self.model, self.gap['id'])
        reference = draft['draftId'] + ':1'
        self.assertEqual(confirmed['drafts'], [reference])
        body = dict(self.body(confirmed), id='GA-'+'B'*32, action='draft_ready', relatedRefs=[reference])
        result = gap_workbench.submit(self.model, body)
        self.assertEqual(result['state']['disposition'], 'draft_ready')
        with self.assertRaises(ValueError):
            gap_drafts.review_reference(self.model, dict(self.gap, caseRefs=['OTHER']), reference)
        with patch.object(gap_drafts, 'context', return_value=ctx):
            gap_drafts.save(self.model, dict(expectedSnapshotId='S', profileId='P', previewDigest='D',
                caseId='C', expectationId='E', anchorId='A', draftId=draft['draftId'],
                expectedRevision=1, requestId='b'*32, replacement='newer', reason='reason'))
        with self.assertRaises(ValueError):
            gap_drafts.review_reference(self.model, self.gap, reference)


class GapSourceAnchorHashTest(unittest.TestCase):
    def test_draft_context_excludes_rtl_and_other_profiles(self):
        model = SimpleNamespace(snapshot_id='S', profile='P', resolved={'A', 'R', 'Q'},
            records={'A': dict(kind='Anchor', artifact='S'), 'R': dict(kind='Anchor', artifact='Rtl'),
                     'Q': dict(kind='Anchor', artifact='Other'),
                     'S': dict(kind='Artifact', artifactKind='spec', profiles=['P']),
                     'Rtl': dict(kind='Artifact', artifactKind='rtl', profiles=['P']),
                     'Other': dict(kind='Artifact', artifactKind='spec', profiles=['Q'])},
            anchor_spans={'A': dict(startLine=1, startColumn=1, endLine=1, endColumn=2)},
            sources={'S': SimpleNamespace(hash='hash', range_text=lambda *args: 'x')})
        with patch.object(gap_drafts, 'interaction_observation',
                          return_value=(dict(sourceAnchorRefs=['A', 'R', 'Q']), 'D')):
            ctx = gap_drafts.context(model, 'C', 'E')
        self.assertEqual(set(ctx['anchors']), {'A'})

    def test_resolved_anchor_includes_source_hash(self):
        from types import SimpleNamespace
        from sael.analysis.gap_workbench import _source_anchor
        model = SimpleNamespace(resolved={'A'}, anchor_spans={'A': {'startLine': 1}},
                                records={'A': {'artifact': 'SPEC'}},
                                sources={'SPEC': SimpleNamespace(hash='sha256-source')})
        self.assertEqual(_source_anchor(model, 'A'),
                         dict(artifact='SPEC', span={'startLine': 1}, hash='sha256-source'))
        self.assertIsNone(_source_anchor(model, 'missing'))
