import sys
import unittest
import json
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from browse import BrowseIndex


class PatternCatalogTest(unittest.TestCase):
    def test_concurrent_catalog_build_failure_is_shared_and_retryable(self):
        index = BrowseIndex([dict(id='REQ-1', kind='Requirement', title='One', sourceAnchors=[])])
        started, waiting, release = Event(), Event(), Event()
        class ObservedFuture(Future):
            def result(self, timeout=None):
                waiting.set()
                return super().result(timeout)
        def fail(*args):
            started.set()
            if not release.wait(5):
                raise TimeoutError('test synchronization')
            raise ValueError('catalog failed')
        with patch('browse.Future', ObservedFuture), patch.object(index, '_build_pattern_catalog',
                side_effect=fail) as build, ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(index.pattern_catalog, 'REQ-1')
            self.assertTrue(started.wait(5))
            second = pool.submit(index.pattern_catalog, 'REQ-1')
            try:
                self.assertTrue(waiting.wait(5))
            finally:
                release.set()
            for result in (first, second):
                with self.assertRaisesRegex(ValueError, 'catalog failed'):
                    result.result(timeout=5)
            self.assertEqual(build.call_count, 1)
        self.assertEqual(index.pattern_catalog('REQ-1')['total'], 0)

    def test_verification_sort_keeps_evidence_states_and_profile_separate(self):
        rows = [dict(id='REQ-1', kind='Requirement', title='One', sourceAnchors=[])]
        for pid, profile in [('VP-A', 'default'), ('VP-B', 'default'),
                             ('VP-C', 'default'), ('VP-D', 'other')]:
            rows.append(dict(id=pid, kind='VerificationPattern', title=pid, profiles=[profile],
                lifecycle='draft', method='simulation',
                requirements=['REQ-1'], expected=[dict(id='CP-1')]))
        index = BrowseIndex(rows)
        evidence = SimpleNamespace(states={('VP-A', 'CP-1'): ('pass', 1),
            ('VP-B', 'CP-1'): ('fail', 1), ('VP-C', 'CP-1'): ('stale', 0)})
        with self.assertRaises(ValueError):
            index.pattern_catalog('REQ-1', sort='verification')
        page = index.pattern_catalog('REQ-1', sort='verification', evidence=evidence,
                                     evidence_profile='default', valid_traces=set())
        self.assertEqual([item['id'] for item in page['items']], ['VP-B', 'VP-C', 'VP-A', 'VP-D'])
        other = index.pattern_catalog('REQ-1', sort='verification', evidence=evidence,
                                      evidence_profile='other', valid_traces=set())
        self.assertEqual(other['items'][0]['id'], 'VP-D')

    def test_summary_columns_sort_across_pages(self):
        rows = [dict(id='REQ-1', kind='Requirement', title='One', sourceAnchors=[])]
        for i in range(65):
            value = f'{64-i:03}'
            rows.append(dict(id=f'VP-{i:03}', kind='VerificationPattern', title=str(i),
                method='simulation', lifecycle=value, profiles=[value], viewpoints=[value],
                requirements=['REQ-1'], preconditions=[dict(text=value)],
                stimulus=[dict(action=value)], expected=[dict(expected=value)]))
        index = BrowseIndex(rows)
        for field in ('viewpoints', 'profiles', 'preconditions', 'stimulus', 'expected', 'lifecycle'):
            with self.subTest(field=field):
                first = index.pattern_catalog('REQ-1', sort=field)
                last = index.pattern_catalog('REQ-1', sort=field, start=first['next'])
                self.assertEqual(first['items'][0]['id'], 'VP-064')
                self.assertEqual(last['items'][-1]['id'], 'VP-000')
                self.assertEqual(index.pattern_catalog('REQ-1', sort=field,
                    descending=True)['items'][0]['id'], 'VP-000')

    def test_filter_sort_and_page_entire_scope(self):
        rows = [dict(id='REQ-1', kind='Requirement', title='One', sourceAnchors=[])]
        for i in range(123):
            rows.append(dict(id=f'VP-{i:03}', kind='VerificationPattern', title=f'境界 {122-i:03}',
                method='simulation', lifecycle='draft', profiles=['default'], requirements=['REQ-1'],
                viewpoints=['BOUNDARY' if i == 7 else 'FUNCTIONAL'],
                expected=[dict(expected=f'value {i}')] * 3))
        index = BrowseIndex(rows)
        first = index.pattern_catalog('REQ-1', 'SIMULATION', 'title')
        second = index.pattern_catalog('REQ-1', 'simulation', 'title', start=first['next'])
        last = index.pattern_catalog('REQ-1', 'simulation', 'title', start=second['next'])
        self.assertEqual((first['total'], len(first['items']), len(last['items']), last['next']), (123, 50, 23, None))
        self.assertEqual(first['items'][0]['id'], 'VP-122')
        self.assertEqual(first['items'][0]['expectedCount'], 3)
        self.assertEqual(len(first['items'][0]['expected']), 2)
        from jsonschema import Draft202012Validator
        api = json.loads((Path(__file__).resolve().parents[2] / 'contracts/api/openapi.json').read_text(encoding='utf8'))
        schema = api['paths']['/api/browse/{snapshot}/pattern-catalog/{requirement}']['get']['responses']['200']['content']['application/json']['schema']
        Draft202012Validator(schema).validate(first)
        self.assertEqual(index.pattern_catalog('REQ-1', '境界', 'title', True)['items'][0]['id'], 'VP-000')
        self.assertEqual(index.pattern_catalog('REQ-1', 'missing')['total'], 0)
        viewpoint = index.pattern_catalog('REQ-1', 'boundary')
        self.assertEqual(viewpoint['total'], 1)
        self.assertEqual(viewpoint['items'][0]['viewpoints'], ['BOUNDARY'])
        self.assertEqual(index.pattern_catalog('REQ-1', profile='default')['total'], 123)
        self.assertEqual(index.pattern_catalog('REQ-1', profile='other')['total'], 0)
        self.assertEqual(index.pattern_catalog('REQ-1')['total'], 123)
        with self.assertRaises(ValueError):
            index.pattern_catalog('REQ-1', sort='invalid')
        with self.assertRaises(KeyError):
            index.pattern_catalog('REQ-UNKNOWN')


if __name__ == '__main__':
    unittest.main()
