import unittest

from sael.analysis.spec_completeness import evaluate, scope_key
from sael.analysis.spec_completeness_targets import scope_digest


class ScopeGuards(unittest.TestCase):
    def test_missing_approval_or_required_dimension_never_completes(self):
        scope = dict(id='S', snapshotId='SN', profileId='P', catalogDigest='C', partitionDigest='D',
                     ruleSetDigest='R', bounds=dict(dimensions=['source', 'interaction']), approvalState='approved')
        row = dict(expectedCount='1', enumeratedCount='1', evaluatedCount='1', reviewedCount='1',
                   excludedCount='0', excludedApprovedCount='0', unknownCount='0', blockedCount='0', failedCount='0')
        gate = dict(scopeFixed=True, cursorExhausted=True, missingMaterials=0, undecidedApplicability=0)
        self.assertTrue(evaluate(scope, dict(source=row, interaction=row), gate)['complete'])
        partial = evaluate(scope, dict(source=row), gate)
        self.assertFalse(partial['complete'])
        self.assertIn('interaction: dimension not provided', partial['unknown'])
        no_approval = {k: v for k, v in scope.items() if k != 'approvalState'}
        self.assertFalse(evaluate(no_approval, dict(source=row, interaction=row), gate)['complete'])
        draft = dict(scope, approvalState='draft')
        self.assertNotEqual(scope_key(scope), scope_key(draft))
        self.assertNotEqual(scope_digest(scope), scope_digest(draft))
