import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from sael.server.code_viewer_view import _end_tree, anchor_window_page, anchor_point_page


class CodeViewerAnchorPagesTest(unittest.TestCase):
    def test_geometry_is_materialized_only_for_requested_artifact(self):
        span = dict(startLine=1, startColumn=1, endLine=1, endColumn=4)
        anchors = [dict(id='A', artifact='rtl', snapshot=dict(contentHash='h')),
                   dict(id='B', artifact='uvm', snapshot=dict(contentHash='h'))]
        source = SimpleNamespace(hash='h', lf_hash='lf')
        model = SimpleNamespace(by_kind={'Anchor': anchors, 'Trace': [dict(id='T', scope=['P'],
                                lifecycle='approved', anchors=[dict(anchorId='A', role='implementation')])]},
            resolved={'A', 'B'}, stale=set(), sources={'rtl': source, 'uvm': source},
            anchor_spans={'A': span, 'B': span}, profile='P', valid_traces={'T'})
        page, _ = anchor_window_page(model, 'rtl', 'h', 1, 1)
        self.assertEqual(page[0]['state'], 'approved')
        self.assertEqual(set(model._code_view_anchor_index), {'rtl'})
        page, _ = anchor_window_page(model, 'uvm', 'h', 1, 1)
        self.assertEqual(page[0]['state'], 'unknown')
        self.assertEqual(set(model._code_view_anchor_index), {'rtl', 'uvm'})

    def test_point_pages_skip_unrelated_columns_and_respect_exclusive_ends(self):
        rows = []
        for i in range(10000):
            span = dict(startLine=1, startColumn=2*i+1, endLine=1, endColumn=2*i+3)
            rows.append(dict(id=f'A{i}', startLine=1, endLine=1, span=span, version='h'))
        rows.append(dict(id='long', startLine=1, endLine=3, version='h',
                         span=dict(startLine=1, startColumn=20001, endLine=3, endColumn=2)))
        model = SimpleNamespace(_code_view_anchor_index={'rtl': (rows, [1]*len(rows), _end_tree(rows))})
        page, cursor = anchor_point_page(model, 'rtl', 'h', 1, 19999, limit=1)
        self.assertEqual([r['id'] for r in page], ['A9999'])
        self.assertIsNone(cursor)
        self.assertEqual([r['id'] for r in anchor_point_page(model, 'rtl', 'h', 2, 1)[0]], ['long'])
        self.assertEqual(anchor_point_page(model, 'rtl', 'h', 3, 2), ([], None))
        page, cursor = anchor_point_page(model, 'rtl', 'h', 1, 19998, limit=1)
        self.assertIsNone(cursor)
        # Two anchors can cover the same point at a shared start.
        rows2 = [dict(rows[-1], id=f'B{i}') for i in range(5)]
        other = SimpleNamespace(_code_view_anchor_index={'rtl': (rows2, [1]*5, _end_tree(rows2))})
        page, cursor = anchor_point_page(other, 'rtl', 'h', 2, 1, limit=2)
        self.assertEqual([r['id'] for r in page], ['B0', 'B1'])
        self.assertEqual(cursor, 2)
        self.assertEqual([r['id'] for r in anchor_point_page(other, 'rtl', 'h', 2, 1, cursor)[0]], ['B2', 'B3', 'B4'])
        self.assertEqual(anchor_point_page(other, 'rtl', 'old', 2, 1), ([], None))
        self.assertEqual(other._code_view_point_indexes['rtl'][0].typecode, 'Q')
        with self.assertRaises(ValueError):
            anchor_point_page(other, 'rtl', 'h', 0, 1)

    def test_point_index_falls_back_for_large_coordinates(self):
        col = 1 << 32
        rows = [dict(id='A', startLine=1, endLine=1, version='h',
                     span=dict(startLine=1, startColumn=col, endLine=1, endColumn=col+2))]
        model = SimpleNamespace(_code_view_anchor_index={'rtl': (rows, [1], _end_tree(rows))})
        self.assertEqual(anchor_point_page(model, 'rtl', 'h', 1, col+1)[0], rows)
        self.assertEqual(anchor_point_page(model, 'rtl', 'h', 1, col+2), ([], None))

    def test_parallel_point_requests_share_one_snapshot_index(self):
        rows = [dict(id='A', startLine=1, endLine=1, version='h',
                     span=dict(startLine=1, startColumn=1, endLine=1, endColumn=4))]
        model = SimpleNamespace(_code_view_anchor_index={'rtl': (rows, [1], _end_tree(rows))})
        with ThreadPoolExecutor(max_workers=8) as pool:
            pages = list(pool.map(lambda _: anchor_point_page(model, 'rtl', 'h', 1, 2), range(50)))
        self.assertTrue(all(page == (rows, None) for page in pages))
        self.assertEqual(len(model._code_view_point_indexes), 1)

    def test_dense_overlapping_anchors_are_bounded_and_resumable(self):
        rows = [dict(id=f'A{i}', startLine=1, endLine=100, version='h') for i in range(1000)]
        model = SimpleNamespace(_code_view_anchor_index={'rtl': (rows, [1] * len(rows), _end_tree(rows))})
        cursor, ids = 0, []
        while cursor is not None:
            page, following = anchor_window_page(model, 'rtl', 'h', 50, 50, cursor, limit=73)
            self.assertLessEqual(len(page), 73)
            ids.extend(row['id'] for row in page)
            if following is not None:
                self.assertGreater(following, cursor)
            cursor = following
        self.assertEqual(ids, [row['id'] for row in rows])
        self.assertEqual(anchor_window_page(model, 'rtl', 'other', 50, 50), ([], None))
        with self.assertRaises(ValueError):
            anchor_window_page(model, 'rtl', 'h', 50, 50, 1001)
