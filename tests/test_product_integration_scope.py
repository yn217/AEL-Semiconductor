import tests  # checkout bootstrap
import unittest

from sael.core.release_gate import (M2_REQUIREMENTS, M2_ACCEPTANCE, M2_DEV_TASKS,
                                   m2_policy_digest, scope_digest)
from sael.core.release_scope_contract import assess_scope, mvp_requirement


COMMIT = 'a' * 40


def scope(**updates):
    result = dict(stage='M2', baselineCommit=COMMIT, requirementIds=sorted(M2_REQUIREMENTS),
                  acceptanceIds=sorted(M2_ACCEPTANCE), devTaskIds=sorted(M2_DEV_TASKS), excludedIds=[],
                  policyDigest=m2_policy_digest(), approvalRef='scope-review')
    result.update(updates)
    return result


class ReleaseScopeTests(unittest.TestCase):
    def test_defined_scope_is_not_approval(self):
        result = assess_scope(scope(approvalRef=None), current_commit=COMMIT)
        self.assertEqual((result['status'], result['baselineStatus'], result['approvalStatus']),
                         ('defined', 'current', 'unapproved'))
        self.assertEqual(result['specToDevTask'], {'33': 'DEV-019', '34': 'DEV-020',
                                                   '35': 'DEV-019', '36': 'DEV-020'})

    def test_omissions_and_policy_changes_are_invalid(self):
        s = scope()
        s['requirementIds'].remove('PRD-001')
        s['acceptanceIds'].remove('DT-AT-01')
        s['policyDigest'] = 'b' * 64
        result = assess_scope(s, current_commit=COMMIT)
        self.assertEqual(result['status'], 'invalid')
        self.assertIn('M2_POLICY_MISMATCH', [d['code'] for d in result['diagnostics']])
        self.assertEqual({d.get('id') for d in result['diagnostics'] if d['code'] == 'M2_SCOPE_ITEM_OMITTED'},
                         {'PRD-001', 'DT-AT-01'})

    def test_approval_requires_current_human_bound_record(self):
        s = scope()
        approval = dict(id='scope-review', provenance='human_approval', reviewerType='human',
                        reviewerId='reviewer', result='approved', scopeDigest=scope_digest(s), baselineCommit=COMMIT)
        self.assertEqual(assess_scope(s, current_commit=COMMIT, approvals={'scope-review': approval})['approvalStatus'], 'approved')
        self.assertEqual(assess_scope(s, current_commit='b' * 40, approvals={'scope-review': approval})['approvalStatus'], 'stale')
        self.assertEqual(assess_scope(s, current_commit=COMMIT, approvals={'scope-review': dict(approval, reviewerType='ai')})['approvalStatus'], 'unverified')
        self.assertEqual(assess_scope(s, approvals={'scope-review': approval})['approvalStatus'], 'unknown')

    def test_unreviewed_stages_and_exclusions(self):
        self.assertEqual(assess_scope(scope(stage='M5'))['status'], 'unknown')
        self.assertEqual(assess_scope(scope(stage='M6'))['status'], 'invalid')
        self.assertEqual(assess_scope(scope(excludedIds=['PRD-001']))['status'], 'invalid')
        self.assertEqual(assess_scope(scope(devTaskIds=['DEV-019']))['status'], 'invalid')

    def test_p0_does_not_imply_mvp_must(self):
        self.assertFalse(mvp_requirement(dict(priority='P0')))
        self.assertFalse(mvp_requirement(dict(priority='P0', mvpMust='true')))
        self.assertTrue(mvp_requirement(dict(priority='P0', mvpMust=True)))


if __name__ == '__main__':
    unittest.main()
