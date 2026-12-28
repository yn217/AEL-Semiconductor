import unittest

from unit.test_source_coverage_ledger import entry, scope, unit
from source_coverage_ledger import aggregate, validate_result, validate_scope


class SourceCoverageIntegrityTest(unittest.TestCase):
    def test_source_ownership_and_containment_are_validated(self):
        with self.assertRaisesRegex(ValueError, 'unknown source'):
            validate_scope(scope([dict(unit('P1'), sourceId='OTHER')], []))
        with self.assertRaisesRegex(ValueError, 'different source'):
            validate_scope(scope([unit('P1')], [entry('E1', sourceId='OTHER')]))
        with self.assertRaisesRegex(ValueError, 'cyclic'):
            validate_scope(scope([unit('P1')], [entry('E1', parentId='E2'), entry('E2', parentId='E1')]))
        with self.assertRaisesRegex(ValueError, 'different source unit'):
            validate_scope(scope([unit('P1'), unit('P2')], [entry('E1'), entry('E2', 'P2', parentId='E1')]))

    def test_complete_without_attempt_evidence_is_partial(self):
        result = aggregate(scope([unit('P1')], [entry('E1', attemptRefs=[])]))
        self.assertEqual(result['sourceProcessing']['numerator'], 0)
        self.assertEqual(result['details']['byState']['PARTIAL'], ['E1'])

    def test_missing_manifest_digest_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'input digests'):
            validate_result(dict(primaryIds=['E1'], revisionId='R', inputDigests={}),
                            dict(items=[dict(id='E1', revisionId='R')]))
