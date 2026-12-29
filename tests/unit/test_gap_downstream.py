"""#175 / D21 (GREV-AT-06, GREV-D05, GREV-D06): resolving or risk-accepting a spec gap leaves RTL / verification standing
visible and never turns it into a pass."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gap_workbench
import model_loader

GAP = dict(sourceAnchorRefs=['A1'])


def model(records, reviews=None, valid=None):
    return SimpleNamespace(records=records, reviews=reviews or {}, valid_traces=valid)


def req(rid, anchors):
    return dict(kind='Requirement', sourceAnchors=anchors)


def trace(source, relation):
    return dict(kind='Trace', relation=relation, **{'from': {'id': source}})


class Downstream(unittest.TestCase):
    def test_profile_and_per_requirement_standing(self):
        records = {
            'R1': dict(req('R1', ['A1']), applicability={'profiles': ['P']}),
            'R2': dict(req('R2', ['A1']), applicability={'profiles': ['P']}),
            'OTHER': dict(req('OTHER', ['A1']), applicability={'profiles': ['Q']}),
            'OLD': dict(req('OLD', ['A1']), lifecycle='deprecated'),
            'T1': dict(trace('R1', 'implemented_by'), scope=['P']),
            'T2': dict(trace('R2', 'verified_by'), scope=['P']),
        }
        m = model(records, {'T1': dict(decision='approved')}, valid={'T1', 'T2'})
        m.profile = 'P'
        out = gap_workbench.downstream(m, GAP)
        self.assertEqual(out['requirements'], ['R1', 'R2'])
        self.assertEqual(out['rtl']['byRequirement'], {'R1': 'candidate_only', 'R2': 'no_link'})
        self.assertEqual(out['verification']['byRequirement'], {'R1': 'no_link', 'R2': 'candidate_only'})
        self.assertEqual(out['executed'], 'not_assessed')

    def test_impact_page_preserves_total_and_offset(self):
        from unittest.mock import patch
        standing = dict(requirements=['R1', 'R2', 'R3'])
        m = SimpleNamespace(snapshot_id='S', profile='P')
        with patch.object(gap_workbench, 'view', return_value=dict(downstream=standing)):
            page = gap_workbench.impact_page(m, 'G', 'requirements', 1, 1)
            self.assertEqual((page['items'], page['total'], page['nextOffset']), (['R2'], 3, 2))
            self.assertIsNone(gap_workbench.impact_page(m, 'G', 'requirements', 2, 1)['nextOffset'])

    def test_nothing_registered_is_no_link_and_never_executed(self):
        out = gap_workbench.downstream(model({'R': req('R', ['A1'])}), GAP)
        self.assertEqual((out['requirements'], out['rtl']['status'], out['verification']['status']), (['R'], 'no_link', 'no_link'))
        self.assertEqual(out['executed'], 'not_assessed')

    def test_candidate_approved_and_rejected_links_are_told_apart(self):
        records = {'R': req('R', ['A1']), 'IMPL1': trace('R', 'implemented_by'), 'IMPL2': trace('R', 'implemented_by'),
                   'OB1': dict(kind='VerificationObligation', requirementId='R'),
                   'VP': dict(kind='VerificationPattern', requirements=['R']),
                   'VER': trace('VP', 'verified_by'), 'OTHER': trace('ZZ', 'implemented_by')}
        out = gap_workbench.downstream(model(records), GAP)
        self.assertEqual((out['rtl']['status'], out['rtl']['candidateLinks']), ('candidate_only', ['IMPL1', 'IMPL2']))
        self.assertEqual((out['obligations'], out['patterns']), (['OB1'], ['VP']))
        self.assertEqual(out['verification']['candidateLinks'], ['VER'])
        reviews = {'IMPL1': dict(decision='approved'), 'IMPL2': dict(decision='rejected')}
        out = gap_workbench.downstream(model(records, reviews), GAP)
        self.assertEqual((out['rtl']['status'], out['rtl']['approvedLinks'], out['rtl']['rejectedLinks'], out['rtl']['candidateLinks']),
                         ('candidate_only', ['IMPL1'], ['IMPL2'], []))
        only_rejected = gap_workbench.downstream(model(records, {'IMPL1': dict(decision='rejected'), 'IMPL2': dict(decision='rejected')}), GAP)
        self.assertEqual(only_rejected['rtl']['status'], 'no_link')                    # a rejected link is not coverage
        self.assertEqual(out['verification']['status'], 'no_link')  # no applicable obligation is linked

    def test_an_approved_review_on_an_invalid_trace_is_not_approved_and_rtl_ignores_pattern_links(self):
        records = {'R': req('R', ['A1']), 'VP': dict(kind='VerificationPattern', requirements=['R']),
                   'IMPL': trace('R', 'implemented_by'), 'IMPL_BAD': trace('R', 'implemented_by'),
                   'PAT_IMPL': trace('VP', 'implemented_by')}
        reviews = {'IMPL': dict(decision='approved'), 'IMPL_BAD': dict(decision='approved'), 'PAT_IMPL': dict(decision='approved')}
        out = gap_workbench.downstream(model(records, reviews, valid={'IMPL', 'PAT_IMPL'}), GAP)
        self.assertEqual((out['rtl']['approvedLinks'], out['rtl']['candidateLinks']), (['IMPL'], []))   # IMPL_BAD invalid: dropped
        self.assertNotIn('PAT_IMPL', out['rtl']['approvedLinks'])                      # implemented_by is read from requirements only
        none_valid = gap_workbench.downstream(model(records, reviews, valid=set()), GAP)
        self.assertEqual(none_valid['rtl']['status'], 'no_link')

    def test_one_anchor_fans_out_to_several_obligations_and_patterns_with_separate_standing(self):
        records = {'R1': req('R1', ['A1']), 'R2': req('R2', ['A1']),
                   'OB1': dict(kind='VerificationObligation', requirementId='R1'),
                   'OB2': dict(kind='VerificationObligation', requirementId='R2'),
                   'VP1': dict(kind='VerificationPattern', requirements=['R1']),
                   'VP2': dict(kind='VerificationPattern', requirements=['R1', 'R2']),
                   'IMPL': trace('R1', 'implemented_by'), 'VER': trace('VP2', 'verified_by')}
        out = gap_workbench.downstream(model(records, {'IMPL': dict(decision='approved')}), GAP)
        self.assertEqual((out['obligations'], out['patterns']), (['OB1', 'OB2'], ['VP1', 'VP2']))
        self.assertEqual(out['rtl']['byRequirement'], {'R1': 'candidate_only', 'R2': 'no_link'})
        self.assertEqual(out['verification']['byRequirement'], {'R1': 'undetermined', 'R2': 'undetermined'})
        self.assertEqual(out['executed'], 'not_assessed')

    def test_unrelated_anchors_and_missing_data_do_not_leak_in(self):
        out = gap_workbench.downstream(model({'R': req('R', ['A9'])}), GAP)
        self.assertEqual(out['requirements'], [])
        empty = gap_workbench.downstream(SimpleNamespace(), dict(sourceAnchorRefs=None))
        self.assertEqual((empty['requirements'], empty['rtl']['status'], empty['executed']), ([], 'no_link', 'not_assessed'))

    def test_real_fixture_requirement_shows_unapproved_rtl_and_verification_links(self):
        real = model_loader.load(Path(__file__).resolve().parents[2] / 'examples' / 'sync_fifo')
        out = gap_workbench.downstream(real, dict(sourceAnchorRefs=['ANC-SPEC-003-A']))
        self.assertIn('REQ-FIFO-003-A', out['requirements'])
        self.assertTrue(out['obligations'])
        self.assertEqual(out['rtl']['approvedLinks'], [])                              # the fixture has no approved review
        self.assertEqual(out['executed'], 'not_assessed')


class ThroughTheView(unittest.TestCase):
    def test_a_risk_accepted_gap_still_shows_missing_rtl_and_verification_and_no_pass(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from gap_policy_fixture import install_gap_policy
        with TemporaryDirectory() as tmp:
            gap = dict(id='GAP-1234567890ABCDEF', code='unresolved_basis', caseRefs=['C'], expectationRefs=['E'],
                       sourceAnchorRefs=['A1'], snapshotId='S', profileId='P')
            records = {'A1': dict(kind='Anchor', artifact='SPEC'), 'R': req('R', ['A1']),
                       'SPEC': dict(kind='Artifact', artifactKind='spec', profiles=['P'])}
            m = SimpleNamespace(root=Path(tmp).resolve(), snapshot_id='S', profile='P', resolved={'A1'}, records=records,
                                reviews={}, anchor_spans={'A1': dict(startLine=1, startColumn=1, endLine=1, endColumn=2)})
            install_gap_policy(m.root)
            with patch.object(gap_workbench, 'gap_candidates', side_effect=lambda _: [gap]):
                view = gap_workbench.view(m, gap['id'])
                body = lambda v, **kw: dict(id='GA-' + kw.pop('n') * 32, gapId=gap['id'], expectedRevision=v['state']['revision'],
                    expectedDigest=v['state']['digest'], previousActionId=v['state']['head'], snapshotId='S', profileId='P',
                    reason='reviewed', relatedRefs=[], actorId='reviewer', limitedScopeAcknowledged=True,
                    confirmedByUser=True, **kw)
                gap_workbench.submit(m, body(view, n='A', action='confirm'))
                gap_workbench.submit(m, body(gap_workbench.view(m, gap['id']), n='B', action='accept_risk'))
                after = gap_workbench.view(m, gap['id'])
        self.assertEqual((after['state']['review'], after['state']['disposition']), ('confirmed', 'accepted_risk'))
        down = after['downstream']
        self.assertEqual((down['requirements'], down['rtl']['status'], down['verification']['status'], down['executed']),
                         (['R'], 'no_link', 'no_link', 'not_assessed'))


if __name__ == '__main__':
    unittest.main()
