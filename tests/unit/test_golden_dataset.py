import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import golden_dataset as g


def entry(**kw):
    base = {'datasetId': 'SEMICON-GOLD', 'revision': 'GOLD-001', 'caseId': 'FIFO-001',
            'familyId': 'F1', 'split': 'HOLDOUT', 'ipKinds': ['FIFO'], 'difficulty': ['L3'],
            'sourceArtifactRef': 'S', 'sourceDigest': 'sha256-x', 'goldObligationSetRef': 'G',
            'oracleRef': 'O', 'knownFindingsRefs': ['GAP-001'], 'reviewState': 'APPROVED',
            'licenseRef': 'L', 'author': 'author', 'approver': 'reviewer'}
    base.update(kw)
    return base


class GoldenTest(unittest.TestCase):
    def test_kinds_and_labels(self):
        self.assertEqual(len(g.GLD_KINDS), 20)
        self.assertEqual(len(g.LABELS), 9)

    def test_valid_manifest(self):
        self.assertEqual(g.validate_manifest([entry()]), [])

    def test_missing_license_and_bad_split(self):
        errs = g.validate_manifest([entry(licenseRef='', split='X')])
        self.assertTrue(any('licenseRef' in e for e in errs))
        self.assertTrue(any('bad split' in e for e in errs))

    def test_family_must_not_span_splits(self):
        errs = g.validate_manifest([entry(), entry(caseId='B', split='DEV')])
        self.assertTrue(any('spans splits' in e for e in errs))
        self.assertEqual(g.validate_manifest([entry(), entry(caseId='R', split='REGRESSION')]), [])

    def test_author_approver_separation(self):
        self.assertTrue(g.validate_manifest([entry(author='a', approver='a')]))
        self.assertTrue(g.validate_manifest([entry(author='', approver='reviewer')]))
        self.assertTrue(g.validate_manifest([entry(author=' A ', approver='a')]))

    def test_public_package_isolation(self):
        pub = g.public_package(entry())
        self.assertEqual(g.check_public_package(pub), [])
        self.assertTrue(g.check_public_package(entry()))
        poisoned = entry(extra={'oracle': 'secret'}, ipKinds=[{'gold': 'secret'}])
        self.assertNotIn('extra', g.public_package(poisoned))
        self.assertNotIn('ipKinds', g.public_package(poisoned))
        self.assertTrue(g.check_public_package({'ipKinds': [{'gold': 'secret'}]}))

    def test_holdout_permission(self):
        self.assertFalse(g.can_view_holdout(entry(), 'author'))
        self.assertTrue(g.can_view_holdout(entry(), 'dataset_admin'))

    def test_fifo_oracle_never_infers_undefined(self):
        for rst, req, full, rd in itertools.product((0, 1), repeat=4):
            state, acc = g.fifo_write_oracle(rst, req, full, rd)
            if req and not rst and not full:
                self.assertEqual((state, acc), ('DEFINED', True))
            elif req and rst:
                self.assertEqual((state, acc), ('DEFINED', False))
            else:
                self.assertEqual((state, acc), ('UNDEFINED', None))
        self.assertEqual(g.fifo_write_oracle(0, 1, 1, 1)[0], 'UNDEFINED')
        self.assertEqual(g.fifo_write_oracle(0, 1, 1, 0)[0], 'UNDEFINED')


if __name__ == '__main__':
    unittest.main()
