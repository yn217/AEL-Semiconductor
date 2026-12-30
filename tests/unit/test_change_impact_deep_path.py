from types import SimpleNamespace
import unittest

from sael.analysis.change_impact import compare, dependency_path_page, incoming_page


class DeepImpactPathTest(unittest.TestCase):
    def test_cycle_and_incoming_edges_remain_visible(self):
        records = {'A': dict(kind='Requirement', parent='C'),
                   'B': dict(kind='Requirement', parent='A'),
                   'C': dict(kind='Requirement', parent='B')}
        def snapshot(name, revision):
            return SimpleNamespace(root='project', profile='p', snapshot_id=name, records=records,
                record_digests=dict(A=revision, B='b', C='c'), sources={}, resolved=set())
        rows = compare(snapshot('old', 'a1'), snapshot('new', 'a2'))
        self.assertEqual(rows.by_id['B']['dependencyCycle'], dict(id='A', size=3))
        self.assertEqual(incoming_page(rows, 'A')['items'][0]['source'], 'C')
        self.assertEqual(incoming_page(rows, 'A')['items'][0]['versions'], ['before', 'after'])

    def test_summary_is_bounded_but_full_path_remains_pageable(self):
        records = {f'R{i:03}': dict(kind='Requirement', **({'parent': f'R{i-1:03}'} if i else {}))
                   for i in range(80)}
        def snapshot(name, root_digest):
            digests = {key: 'unchanged' for key in records}
            digests['R000'] = root_digest
            return SimpleNamespace(root='project', profile='p', snapshot_id=name, records=records,
                                   record_digests=digests, sources={}, resolved=set())
        old, new = snapshot('old', 'a'), snapshot('new', 'b')
        rows = compare(old, new)
        last = rows.by_id['R079']
        self.assertTrue(last['reasonPathTruncated'])
        self.assertEqual(len(last['reasonPath']), 32)
        self.assertEqual(last['root'], 'R000')
        page = dependency_path_page(rows, 'R079', limit=50)
        self.assertEqual(page['nextOffset'], 50)
        tail = dependency_path_page(rows, 'R079', offset=50, limit=50)
        self.assertIsNone(tail['nextOffset'])
        self.assertEqual(tail['steps'][0]['source'], 'R000')
        self.assertEqual(last['scopeDigest'], compare(old, new).by_id['R079']['scopeDigest'])
