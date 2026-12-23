from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gap_review import GapConflict, GapState, apply_action, current_view


class GapReviewTest(unittest.TestCase):
    def setUp(self):
        self.state = GapState('G', 1, 'gap-digest', 'default', ('cell',), ('spec-unit',))
        self.refs = {'P': 'Proposal', 'E': 'Anchor'}
        self.rechecks = {'clear': ('S2', 'default', 'gap-digest', False),
                         'present': ('S2', 'default', 'gap-digest', True)}

    def action(self, op, **changes):
        return dict(dict(id='A' + str(len(self.state.history)), gapRef='G', gapRevision=1,
                         gapDigest='gap-digest', profileId='default', previousActionId=self.state.head,
                         action=op, reason='Reviewed scope', relatedRefs=[], recheckSnapshotId=None,
                         evaluationDigest=None), **changes)

    def apply(self, action, approved=True):
        return apply_action(self.state, action, verify_review=lambda _, **scope: approved,
                            references=self.refs, snapshot_id='S2', rechecks=self.rechecks,
                            basis=dict(approvable=True))

    def advance(self, op, **changes):
        self.state, applied = self.apply(self.action(op, **changes))
        self.assertTrue(applied)

    def test_pending_conflict_and_resolution(self):
        confirm = self.action('confirm')
        self.assertEqual(self.apply(confirm, False), (self.state, False))
        self.advance('confirm')
        with self.assertRaises(GapConflict):
            self.apply(confirm)
        self.advance('draft_ready', relatedRefs=['P'])
        self.advance('recheck', recheckSnapshotId='S2', evaluationDigest='clear')
        self.advance('resolve', recheckSnapshotId='S2', evaluationDigest='clear')
        self.assertEqual((self.state.review, self.state.disposition), ('confirmed', 'resolved'))
        self.advance('reopen')
        self.assertEqual(self.state.disposition, 'open')

    def test_candidate_cannot_resolve_even_with_clearing_recheck(self):
        before = self.state
        with self.assertRaises(ValueError):
            self.apply(self.action('resolve', recheckSnapshotId='S2', evaluationDigest='clear'))
        self.assertEqual(self.state, before)
        self.assertEqual((self.state.review, self.state.disposition), ('candidate', 'open'))

    def test_reject_reopen_and_risk(self):
        with self.assertRaises(ValueError):
            self.apply(self.action('resolve'))
        self.advance('reject', relatedRefs=['E'])
        self.advance('reopen')
        self.assertEqual(self.state.review, 'candidate')
        self.advance('confirm')
        self.advance('accept_risk')
        self.assertEqual(self.state.disposition, 'accepted_risk')

    def test_recheck_must_clear_current_diagnostic(self):
        self.advance('confirm')
        with self.assertRaises(GapConflict):
            self.apply(self.action('recheck', recheckSnapshotId='S1', evaluationDigest='clear'))
        self.advance('recheck', recheckSnapshotId='S2', evaluationDigest='present')
        with self.assertRaises(ValueError):
            self.apply(self.action('resolve', recheckSnapshotId='S2', evaluationDigest='present'))
        stale = current_view(self.state, 2, 'new-digest', 'default')
        self.assertEqual(stale.review, 'stale')
        self.assertEqual(stale.history, self.state.history)

    def test_unresolved_references_and_invalid_transition(self):
        self.advance('request_input', relatedRefs=['E'])
        self.advance('confirm')
        with self.assertRaises(ValueError):
            self.apply(self.action('draft_ready', relatedRefs=['missing']))
        with self.assertRaises(ValueError):
            self.apply(self.action('draft_ready', relatedRefs=['E']))

    def test_confirmation_requires_limited_scope_attestation(self):
        from dataclasses import replace
        self.state = replace(self.state, missing_units=('unavailable-spec',))
        seen = []
        def verify(action, *, limited_scope_required):
            seen.append(limited_scope_required)
            return False
        result, applied = apply_action(self.state, self.action('confirm'), verify_review=verify,
                                       references=self.refs, snapshot_id='S2', rechecks=self.rechecks,
                                       basis=dict(approvable=True))
        self.assertEqual(seen, [True])
        self.assertFalse(applied)
        self.assertEqual(result.review, 'candidate')

    def test_confirmation_requires_specification_basis(self):
        from source_completeness import approval_basis
        units = [dict(id='S1', origin='spec', fetched=True, status='extracted', sourceRef='spec#1'),
                 dict(id='S2', origin='spec', fetched=False, status='unprocessed'),
                 dict(id='R1', origin='rtl', fetched=True, status='extracted')]
        ok = lambda *_a, **_k: True
        for refs in (['R1'], ['S2'], ['R1', 'S2'], []):
            basis = approval_basis(dict(evidenceRefs=refs), units)
            with self.assertRaises(ValueError, msg=refs):
                apply_action(self.state, self.action('confirm'), verify_review=ok,
                             references=self.refs, snapshot_id='S2', rechecks=self.rechecks, basis=basis)
        with self.assertRaises(ValueError):
            apply_action(self.state, self.action('confirm'), verify_review=ok,
                         references=self.refs, snapshot_id='S2', rechecks=self.rechecks)
        basis = approval_basis(dict(evidenceRefs=['S1', 'R1']), units)
        state, applied = apply_action(self.state, self.action('confirm'), verify_review=ok,
                                      references=self.refs, snapshot_id='S2', rechecks=self.rechecks, basis=basis)
        self.assertTrue(applied)
        self.assertEqual(state.review, 'confirmed')


if __name__ == '__main__':
    unittest.main()
