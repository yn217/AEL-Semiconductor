import unittest

from sael.verification.verification_discovery_ledger import VIEWPOINTS, fixed_scope_gate


class FixedScopeGateTests(unittest.TestCase):
    def test_full_matrix_and_missing_or_unreviewed_na(self):
        rows = [dict(requirementId='R', acceptanceId='A', profileId='P', viewpointId=v,
                     state='applicable') for v in VIEWPOINTS]
        args = dict(leaf_acceptances=[('R', 'A')], profiles=['P'], assessments=rows,
                    queue_counts=dict(registered=1, unprocessed=0, partial=False), expected_targets=1,
                    enumeration_complete=True, unreviewed_targets=0, source_blocked=0,
                    source_unclassified=0, scope_fixed=True)
        self.assertTrue(fixed_scope_gate(**args)['complete'])
        self.assertFalse(fixed_scope_gate(**dict(args, assessments=rows[:-1]))['complete'])
        self.assertFalse(fixed_scope_gate(**dict(args, assessments=rows + rows[:1]))['complete'])
        na = dict(rows[0], state='not_applicable', reason='not used', reviewValid=False)
        self.assertFalse(fixed_scope_gate(**dict(args, assessments=[na] + rows[1:]))['complete'])
        self.assertTrue(fixed_scope_gate(**dict(args, assessments=[dict(na, reviewValid=True)] + rows[1:]))['complete'])
        self.assertFalse(fixed_scope_gate(**dict(args, enumeration_complete=False))['complete'])
        self.assertFalse(fixed_scope_gate(**dict(args, source_blocked=None))['complete'])
