from datetime import datetime, timezone
from types import SimpleNamespace
import unittest

import verification_signoff as signoff
import verification_waiver as waiver
import verification_waiver_view as view

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
D = 'a' * 64
W = dict(id='W1', targetId='OB1', targetDigest=D, profileId='P1', ruleId='R1',
         lifecycle='approved', reviewedAt='2026-12-01T00:00:00Z', expiresAt='2026-12-23T00:00:00Z',
         extensions={'risk': {'category': 'not_applicable', 'evidenceRefs': ['E1']}})


class ScopeGuards(unittest.TestCase):
    def test_canonical_waiver_requires_current_approval(self):
        check = lambda w, r: waiver.canonical_diagnostic_waiver_valid(w, D, 'P1', NOW, r)
        self.assertTrue(check(W, {'decision': 'approved'}))
        self.assertFalse(check(W, None))
        self.assertFalse(check(W, {'decision': 'rejected'}))
        self.assertFalse(check(dict(W, expiresAt=NOW.isoformat()), {'decision': 'approved'}))
        self.assertFalse(check(dict(W, extensions={'risk': {'category': 'known_defect'}}), {'decision': 'approved'}))

    def test_view_requires_rule_and_evidence_resolution(self):
        model = SimpleNamespace(profile='P1', records={'OB1': {'ruleId': 'R1'}, 'E1': {}}, diagnostics=[])
        review = {'reviewState': 'approved'}
        self.assertEqual(view._evaluation(model, W, NOW, review, {'OB1': D}), 'effective')
        del model.records['E1']
        self.assertEqual(view._evaluation(model, W, NOW, review, {'OB1': D}), 'unknown')
        self.assertEqual(view._evaluation(model, W, NOW, {'reviewState': 'proposed'}, {'OB1': D}), 'unapproved')

    def test_review_timestamp_requires_timezone(self):
        decision = dict(baselineDigest='B', gateResultDigest='G', actorRef='A', decision='approve', reason='',
                        at='2026-12-22T00:00:00')
        self.assertIn('BAD_TIMESTAMP', [f['code'] for f in signoff.validate('ReviewDecision', decision)])
        self.assertEqual(signoff.validate('ReviewDecision', dict(decision, at='2026-12-22T00:00:00Z')), [])


if __name__ == '__main__':
    unittest.main()
