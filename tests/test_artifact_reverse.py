import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_link_reconciliation as fixtures
from sael.server.app import display_records
from sael.server.browse import BrowseIndex
from sael.traceability.artifact_reverse import reverse_target_page


class ArtifactReverseTest(unittest.TestCase):
    def test_real_fixture_matches_independent_reconciliation(self):
        fixture = fixtures.ResultAndCoverageLinkTest()
        model = fixture.build()
        self.addCleanup(fixture.doCleanups)
        index = BrowseIndex(display_records(model))
        report = fixtures.link_reconciliation.reconcile(model)
        self.assertTrue(report['consistent'], report['problems'])
        for target in ('ART-RTL', 'ART-SVA', 'ART-COV', 'EV-R1', 'VP-FIFO-003-01'):
            expected = set().union(*(set(ids) for key, ids in report['reverseOf'].items()
                                     if key.split('|')[0] == target))
            self.assertTrue(expected, target)
            page = reverse_target_page(index, target, 0, 1)
            actual = set()
            for start in range(page['total']):
                actual.update(row['requirement'] for row in reverse_target_page(index, target, start, 1)['items'])
            self.assertEqual(actual, expected, target)
            self.assertEqual(page['requirementCount'], len(expected))
            self.assertEqual(page['revision'], index.records[target]['revision'])
        with self.assertRaises(KeyError):
            reverse_target_page(index, 'MISSING')
        with self.assertRaises(ValueError):
            reverse_target_page(index, 'ART-RTL', size=101)


if __name__ == '__main__':
    unittest.main()
