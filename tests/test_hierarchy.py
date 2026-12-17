import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hierarchy import overlap, signal_parts, signal_range


class SignalRangeTest(unittest.TestCase):
    def test_constant_selects(self):
        self.assertEqual(signal_range("data[7:4]"), ("data", 4, 7))
        self.assertEqual(signal_range("data [4 +: 4]"), ("data", 4, 7))
        self.assertEqual(signal_range("data[7 -: 4]"), ("data", 4, 7))
        self.assertEqual(signal_range("data[-2]"), ("data", -2, -2))
        self.assertIsNone(signal_range("data[i]"))
        self.assertIsNone(signal_range("data[1 +: 0]"))
        self.assertIsNone(signal_range("{a,b}"))

    def test_overlap_and_unknown_width(self):
        selected = signal_range("data[7:4]")
        self.assertEqual(overlap(selected, signal_range("data[5]")), "overlap")
        self.assertIsNone(overlap(selected, signal_range("data[3:0]")))
        self.assertIsNone(overlap(selected, signal_range("other[5]")))
        self.assertEqual(overlap(selected, signal_range("data")), "width_unknown")

    def test_concatenations(self):
        self.assertEqual([part for part, _ in signal_parts("{data[7:4], {flag, 1'b0}}")],
                         [("data", 4, 7), ("flag", None, None)])
        self.assertIsNone(signal_parts("{data, other + 1}"))
        self.assertIsNone(signal_parts("{4{data}}"))
        self.assertIsNone(signal_parts("{2'b00, 1'b1}"))
        self.assertIsNone(signal_parts("{data,}"))


if __name__ == "__main__":
    unittest.main()
