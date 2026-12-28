import unittest
from types import SimpleNamespace

from sael.server.code_viewer_view import _end_tree, anchor_window_page


class CodeViewerAnchorPagesTest(unittest.TestCase):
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
