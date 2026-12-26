import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rtl_reverse_inventory import overlaps


def span(a, b):
    return dict(startLine=a, startColumn=1, endLine=b, endColumn=1)


class ReverseOverlapTests(unittest.TestCase):
    def test_half_open_and_nested_ranges(self):
        rows = [((1, 1), (10, 1), "long"), ((3, 1), (4, 1), "short"),
                ((5, 1), (6, 1), "later")]
        index = (tuple(r[0] for r in rows), ((10, 1),) * 3, rows)
        self.assertEqual(overlaps(index, span(4, 5)), (["long"], False))
        self.assertEqual(overlaps(index, span(5, 6)), (["later", "long"], False))
        self.assertTrue(overlaps(index, span(5, 6), limit=1)[1])
        self.assertTrue(overlaps(index, span(4, 5), scan_limit=1)[1])


if __name__ == "__main__":
    unittest.main()
