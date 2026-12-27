import json
import os
import unittest

import bit_mapping as bm

VECTORS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "contracts", "bit-mapping-trace-vectors.json")


def segs_from_map(mapping, src="a", dst="b"):
    """Per-bit map (target LSB first, -1 = constant 0) as unit segments."""
    return [bm.segment(None, dst, 0, t, 1, t, constant=0) if s < 0
            else bm.segment(src, dst, s, t, 1, t) for t, s in enumerate(mapping)]


class BitMappingTests(unittest.TestCase):
    def test_window_reverse_constants_overlap_and_large_width(self):
        segments = [bm.segment("a", "b", 0, 0, 10**9, direction=bm.REVERSE),
                    bm.segment(None, "b", 0, 2, 1, constant=1)]
        result = bm.mapping_window(segments, {"a": 10**9, "b": 10**9}, "b", 1, 3)
        self.assertEqual(result["bits"][0]["sources"][0]["bit"], 10**9 - 2)
        self.assertEqual(len(result["bits"][1]["sources"]), 2)
        self.assertEqual(result["bits"][1]["sources"][1]["constant"], 1)
        self.assertEqual(result["nextFirst"], 4)
        self.assertIn("overlapping_target", {f["kind"] for f in result["findings"]})
        with self.assertRaises(ValueError):
            bm.mapping_window(segments, {"b": 4}, "b", 0, 129)

    def test_large_width_uses_intervals(self):
        width = 10**9
        segments = [bm.segment("a", "b", 0, 0, width - 1)]
        findings = bm.check(segments, {"a": width, "b": width})
        self.assertEqual({f["kind"] for f in findings}, {"target_hole", "source_unused"})
        self.assertTrue(all(len(f["detail"]) < 100 for f in findings))

    def test_contract_vectors(self):
        with open(VECTORS, encoding="utf-8") as f:
            vectors = json.load(f)["vectors"]
        for v in vectors:
            segs = segs_from_map(v["map"])
            got = bm.apply_bits(segs, "b", len(v["map"]), {"a": v["input"]})
            self.assertEqual(got, v["expected"], v["id"])
            widths = {"a": len(v["input"]), "b": len(v["map"])}
            kinds = {f["kind"] for f in bm.check(segs, widths)}
            self.assertNotIn("target_hole", kinds, v["id"])
            self.assertNotIn("out_of_range", kinds, v["id"])

    def test_concat_reverse_extend_truncate_segments(self):
        widths = {"hi": 4, "lo": 4, "out": 8, "r": 4, "x": 8}
        concat = [bm.segment("lo", "out", 0, 0, 4), bm.segment("hi", "out", 0, 4, 4)]
        self.assertEqual(bm.check(concat, widths), [])
        self.assertEqual(bm.apply_bits(concat, "out", 8, {"hi": "1010", "lo": "0011"}), "10100011")
        rev = [bm.segment("hi", "r", 0, 0, 4, direction=bm.REVERSE)]
        self.assertEqual(bm.apply_bits(rev, "r", 4, {"hi": "1000"}), "0001")
        sext = [bm.segment("hi", "out", 0, 0, 4), bm.segment("hi", "out", 3, 4, 1),
                bm.segment("hi", "out", 3, 5, 1), bm.segment("hi", "out", 3, 6, 1),
                bm.segment("hi", "out", 3, 7, 1)]
        self.assertEqual(bm.apply_bits(sext, "out", 8, {"hi": "1010"}), "11111010")
        trunc = [bm.segment("x", "r", 0, 0, 4)]
        found = bm.check(trunc, widths)
        self.assertEqual([(f["kind"], f["certainty"]) for f in found],
                         [("source_unused", "candidate")])
        self.assertIn("4, 5, 6, 7", found[0]["detail"])

    def test_diagnostics(self):
        widths = {"a": 4, "b": 4, "u": None}
        kinds = lambda segs: [(f["kind"], f["certainty"]) for f in bm.check(segs, widths)]
        self.assertIn(("out_of_range", "definite"), kinds([bm.segment("a", "b", 2, 0, 4)]))
        self.assertIn(("unknown_width", "unknown"), kinds([bm.segment("u", "b", 0, 0, 4)]))
        self.assertIn(("target_hole", "definite"), kinds([bm.segment("a", "b", 0, 0, 2)]))
        self.assertIn(("overlapping_target", "definite"),
                      kinds([bm.segment("a", "b", 0, 0, 3), bm.segment("a", "b", 1, 2, 2)]))
        self.assertIn(("invalid_length", "definite"), kinds([bm.segment("a", "b", 0, 0, 0)]))
        self.assertIn(("invalid_direction", "definite"),
                      kinds([bm.segment("a", "b", 0, 0, 2, direction="x")]))
        with self.assertRaises(ValueError):
            bm.apply_bits([bm.segment("a", "b", 0, 0, 2)], "b", 4, {"a": "1111"})

    def test_declared_index(self):
        self.assertEqual(bm.declared_to_offset(7, 0, 3), 3)
        self.assertEqual(bm.declared_to_offset(0, 7, 3), 4)
        self.assertEqual(bm.declared_to_offset(3, 3, 3), 0)
        self.assertIsNone(bm.declared_to_offset(7, 0, 8))
        self.assertIsNone(bm.declared_to_offset(None, 0, 1))

    def test_compose_matches_oracle(self):
        a_to_m = [bm.segment("a", "m", 0, 4, 4, direction=bm.REVERSE),
                  bm.segment("a", "m", 4, 0, 4)]
        m_to_b = [bm.segment("m", "b", 2, 0, 4, direction=bm.REVERSE),
                  bm.segment("m", "b", 0, 4, 2), bm.segment(None, "b", 0, 6, 2, constant=1)]
        composed = bm.compose(a_to_m, m_to_b)
        for text in ("10110010", "01001101", "11110000"):
            mid = bm.apply_bits(a_to_m, "m", 8, {"a": text})
            want = bm.apply_bits(m_to_b, "b", 8, {"m": mid})
            self.assertEqual(bm.apply_bits(composed, "b", 8, {"a": text}), want)

    def test_compose_fanout_preserved(self):
        fan = [bm.segment("a", "m", 0, 0, 1), bm.segment("a", "m", 0, 1, 1)]
        back = [bm.segment("m", "b", 0, 0, 2)]
        out = bm.compose(fan, back)
        self.assertEqual(len(out), 2)
        self.assertEqual(bm.apply_bits(out, "b", 2, {"a": "1"}), "11")


if __name__ == "__main__":
    unittest.main()
