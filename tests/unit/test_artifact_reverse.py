import sys
import unittest
from threading import Lock
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[2] / "tests"))
from unit import test_link_reconciliation as fixtures
from sael.server.app import display_records
from sael.server.browse import BrowseIndex
from sael.traceability.artifact_reverse import reverse_target_page, forward_target_page


class ArtifactReverseTest(unittest.TestCase):
    def test_pages_reuse_sorted_snapshot_results(self):
        index = SimpleNamespace(impact_lock=Lock(), records={}, anchors={})
        with patch('sael.traceability.artifact_reverse._build_reverse_target',
                   return_value={'total': 3, 'items': ['a', 'b', 'c']}) as build:
            self.assertEqual(reverse_target_page(index, 'RTL', 0, 1)['items'], ['a'])
            self.assertEqual(reverse_target_page(index, 'RTL', 1, 2)['items'], ['b', 'c'])
            self.assertEqual(build.call_count, 1)
        with self.assertRaises(ValueError):
            reverse_target_page(index, 'RTL', True, 1)

    def test_chained_reverse_never_promotes_unapproved_links(self):
        for state in ('deferred', 'reproposed', 'proposed', 'stale', 'rejected', 'unknown'):
            index = SimpleNamespace(impact_lock=Lock(), records={
                'REQ': {'kind': 'Requirement'}, 'RTL': {'kind': 'Artifact'},
                'VP': {'kind': 'VerificationPattern'},
                'V': {'id': 'V', 'kind': 'Trace', 'from': {'id': 'REQ'}, 'to': {'id': 'VP'},
                      'relation': 'verified_by', 'reviewState': 'approved'},
                'T': {'id': 'T', 'kind': 'Trace', 'from': {'id': 'VP'}, 'to': {'id': 'RTL'},
                      'relation': 'observed_by', 'reviewState': state, 'anchors': []}}, anchors={})
            self.assertEqual(reverse_target_page(index, 'RTL')['items'][0]['state'], state)
            forward = forward_target_page(index, 'REQ')['items']
            self.assertEqual(next(row for row in forward if row['target'] == 'RTL')['state'], state)

    def test_reverse_target_preserves_trace_role_and_rationale(self):
        index = SimpleNamespace(impact_lock=Lock(), records={
            'REQ': {'kind': 'Requirement'},
            'RTL': {'kind': 'Artifact'},
            'TR': {'id': 'TR', 'kind': 'Trace', 'from': {'id': 'REQ'}, 'to': {'id': 'RTL'},
                   'relation': 'implemented_by', 'reviewState': 'proposed',
                   'rationale': 'Updates the occupancy counter',
                   'anchors': [{'anchorId': 'A', 'role': 'implementation'}]}},
            anchors={'A': {'artifact': 'RTL'}})
        row = reverse_target_page(index, 'RTL')['items'][0]
        self.assertEqual((row['requirement'], row['role'], row['rationale'], row['state']),
                         ('REQ', 'implementation', 'Updates the occupancy counter', 'proposed'))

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
        for req in report['requirements']:
            expected = {link['target'] for link in report['links'] if link['requirement'] == req}
            first = forward_target_page(index, req, 0, 20)
            rows = list(first['items'])
            for start in range(20, first['total'], 20):
                rows.extend(forward_target_page(index, req, start, 20)['items'])
            self.assertEqual({row['target'] for row in rows}, expected, req)
            self.assertEqual(first['targetCount'], len(expected))
        links = forward_target_page(index, 'REQ-FIFO-003-A', size=100)['items']
        self.assertTrue(any(row['category'] == 'coverage' and row['result']['covered'] == 3 for row in links))
        self.assertTrue(any(row['category'] == 'result' and row['result'].get('status') == 'pass' for row in links))
        self.assertTrue(any(row['anchor'] and row['role'] for row in links))


if __name__ == '__main__':
    unittest.main()
