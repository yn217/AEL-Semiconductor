"""Tests for docs/89 8.4 connection and dependency helpers."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import semiconductor_ir as ir


class ConnectionTest(unittest.TestCase):
    def test_range_round_trip_both_directions(self):
        for l, r in ((7, 0), (0, 7), (11, 4), (-2, 5)):
            rng = ir.declared_range(l, r)
            self.assertEqual(rng["width"], abs(l - r) + 1)
            for off in range(rng["width"]):
                self.assertEqual(ir.index_to_offset(rng, ir.offset_to_index(rng, off)), off)
        asc = ir.declared_range(0, 7)
        self.assertEqual(ir.index_to_offset(asc, 7), 0)
        self.assertEqual(ir.offset_to_index(asc, 7), 0)
        with self.assertRaises(ir.IRError):
            ir.index_to_offset(asc, 8)
        with self.assertRaises(ir.IRError):
            ir.index_to_offset(ir.declared_range(7, 0), -1)

    def test_segment_keeps_declared_range(self):
        seg = ir.bit_segment("a", "b", 2, 0, 3, source_range=ir.declared_range(0, 7), target_range=ir.declared_range(7, 0))
        self.assertEqual(seg["sourceDeclaredRange"], {"left": 3, "right": 5})
        self.assertEqual(seg["targetDeclaredRange"], {"left": 2, "right": 0})
        self.assertEqual(ir.validate_bit_mapping([seg]), [])

    def test_segment_errors(self):
        with self.assertRaises(ir.IRError):
            ir.bit_segment("a", "b", 0, 0, 0)
        with self.assertRaises(ir.IRError):
            ir.bit_segment("a", "b", 0, 0, 1, order="sideways")
        with self.assertRaises(ir.IRError):
            ir.bit_segment("a", "b", 6, 0, 3, source_range=ir.declared_range(7, 0))

    def test_overlap_and_missing_keys(self):
        a = ir.bit_segment("a", "t", 0, 0, 4)
        b = ir.bit_segment("b", "t", 0, 3, 2)
        self.assertEqual(ir.validate_bit_mapping([a, b])[0]["rule"], "overlap")
        self.assertEqual(ir.validate_bit_mapping([{"length": 1}])[0]["rule"], "segment")

    def test_reverse_order_pairs(self):
        seg = ir.bit_segment("a", "b", 0, 4, 3, order="reverse")
        self.assertEqual(ir.segment_bit_pairs(seg), [(2, 4), (1, 5), (0, 6)])
        self.assertEqual(ir.segment_bit_pairs(ir.bit_segment("a", "b", 1, 0, 2)), [(1, 0), (2, 1)])

    def test_conversion_keeps_widths(self):
        node = ir.conversion_node("sign_extend", "a", "b", 4, 8)
        self.assertEqual((node["sourceWidth"], node["targetWidth"], node["widthState"]), (4, 8, "known"))
        self.assertEqual(ir.conversion_node("truncate", "a", "b", 8, 4)["targetWidth"], 4)
        self.assertEqual(ir.conversion_node("cast", "a", "b", 8, 3)["widthState"], "known")

    def test_conversion_unknown_and_errors(self):
        node = ir.conversion_node("zero_extend", "a", "b", "unknown", 8)
        self.assertEqual((node["sourceWidth"], node["widthState"]), ("unknown", "unknown"))
        for args in (("zero_extend", "a", "b", 8, 4), ("truncate", "a", "b", 4, 8),
                     ("cast", "a", "b", 0, 4), ("rotate", "a", "b", 4, 4)):
            with self.assertRaises(ir.IRError):
                ir.conversion_node(*args)

    def test_dynamic_select(self):
        sel = ir.dynamic_select("x", 0, 7)
        self.assertEqual((sel["certainty"], sel["candidateRange"]["msbOffset"]), ("conservative", 7))
        self.assertIsNone(ir.dynamic_select("x", certainty="unknown")["candidateRange"])
        for kwargs in ({"candidate_lo": None}, {"candidate_lo": 5, "candidate_hi": 2}, {"certainty": "exact"}):
            with self.assertRaises(ir.IRError):
                ir.dynamic_select("x", **{"candidate_lo": 0, "candidate_hi": 1, **kwargs})

    def test_drivers(self):
        single = ir.analyze_drivers("n", "wire", [{"id": "d1"}])
        self.assertNotIn("diagnosticCandidate", single)
        self.assertFalse(single["singleDriverAssumed"])
        multi = ir.analyze_drivers("n", "tri", [{"id": "d1", "condition": "en1", "direction": "inout"}, {"id": "d2"}])
        cand = multi["diagnosticCandidate"]
        self.assertEqual((cand["netKind"], cand["conditions"], cand["mutuallyExclusive"]), ("tri", ["en1", None], "unknown"))
        self.assertTrue(multi["inout"])
        self.assertEqual(multi["resolution"], "type-defined")
        self.assertEqual(ir.analyze_drivers("n", None, [{"id": "a"}, {"id": "b"}])["resolution"], "unknown")
        with self.assertRaises(ir.IRError):
            ir.analyze_drivers("n", "wire", [{"id": "a"}, {"id": "a"}])


if __name__ == "__main__":
    unittest.main()
