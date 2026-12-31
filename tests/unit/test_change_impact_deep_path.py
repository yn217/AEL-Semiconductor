from types import SimpleNamespace
import unittest

from sael.analysis.change_impact import compare, dependency_path_page, incoming_page, version_dependency_path_page


class DependencyComponentTest(unittest.TestCase):
    def test_self_dependency_is_a_cycle(self):
        from sael.analysis.change_impact import dependency_components
        self.assertEqual(dependency_components(["A", "B"], [("A", "A")]), {"A": ("A", 1)})

    def test_eco_cache_binds_both_snapshots(self):
        from sael.analysis.change_impact import ImpactRows
        from unittest.mock import patch
        old, current, other = object(), object(), object()
        rows = ImpactRows([], old, current)
        with patch("sael.analysis.eco_change_review.build_review", side_effect=[1, 2]) as build:
            self.assertEqual(rows.eco_review(old, current), 1)
            self.assertEqual(rows.eco_review(old, current), 1)
            self.assertEqual(rows.eco_review(old, other), 2)
            self.assertEqual(rows.eco_review(old, other), 2)
            self.assertEqual(build.call_count, 2)


class DeepImpactPathTest(unittest.TestCase):
    def test_added_and_removed_roots_do_not_exist_in_opposite_version(self):
        def snapshot(name, key):
            return SimpleNamespace(root='project', profile='p', snapshot_id=name,
                records={key: dict(kind='Requirement')}, record_digests={key: key}, sources={}, resolved=set())
        rows = compare(snapshot('old', 'A'), snapshot('new', 'B'))
        self.assertFalse(version_dependency_path_page(rows, 'A', 'after')['found'])
        self.assertFalse(version_dependency_path_page(rows, 'B', 'before')['found'])
        self.assertTrue(version_dependency_path_page(rows, 'A', 'before')['found'])
        self.assertTrue(version_dependency_path_page(rows, 'B', 'after')['found'])

    def test_version_paths_do_not_join_incompatible_edges(self):
        rows = SimpleNamespace(by_id={k: dict(change='source_changed' if k == 'A' else 'review_candidate')
                                      for k in 'ABCD'}, incoming={
            'B': [dict(source='A', reason='one', versions=['before'])],
            'C': [dict(source='B', reason='two', versions=['after'])],
            'D': [dict(source='B', reason='three', versions=['before'])]})
        self.assertFalse(version_dependency_path_page(rows, 'C', 'before')['found'])
        self.assertFalse(version_dependency_path_page(rows, 'C', 'after')['found'])
        page = version_dependency_path_page(rows, 'D', 'before', limit=1)
        self.assertEqual(page['steps'][0]['source'], 'B')
        self.assertEqual(page['nextOffset'], 1)
        self.assertEqual(version_dependency_path_page(rows, 'D', 'before', 1, 1)['steps'][0]['source'], 'A')

    def test_removed_link_path_keeps_its_snapshot_version(self):
        def snapshot(name, target):
            records = {'T': dict(kind='Trace', **{'from': {'id': 'A'}, 'to': {'id': target}}),
                       **{key: dict(kind='Requirement') for key in ('A', 'B', 'C')}}
            return SimpleNamespace(root='project', profile='p', snapshot_id=name, records=records,
                record_digests=dict(T=name, A='a', B='b', C='c'), sources={}, resolved=set())
        rows = compare(snapshot('old', 'B'), snapshot('new', 'C'))
        self.assertEqual(rows.by_id['B']['pathVersions'], ['before'])
        self.assertEqual(rows.by_id['C']['pathVersions'], ['after'])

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
