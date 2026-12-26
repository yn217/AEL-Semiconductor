import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import incremental_rtl
import source_index

A = b"module a(input logic x, output logic y);\n  assign y = x;\nendmodule\n"
B = b"module b(input logic [3:0] p, output logic [3:0] q);\n  assign q = p;\nendmodule\n"
C = b"module c(input logic r, output logic s);\n  always_comb s = ~r;\nendmodule\n"


@unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
class IncrementalRtlTest(unittest.TestCase):
    def test_cache_evicts_least_recently_used_without_evicting_on_replace(self):
        cache = incremental_rtl.UnitCache(2)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(cache.get("a"), 1)
        cache.put("a", 3)
        self.assertEqual(cache.get("b"), 2)
        cache.put("c", 4)
        self.assertIsNone(cache.get("a"))
        self.assertEqual(cache.get("b"), 2)
        with self.assertRaises(ValueError):
            incremental_rtl.UnitCache(0)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "rtl.sv"

    def tearDown(self):
        self.tmp.cleanup()

    def run_both(self, raw, cache):
        self.path.write_bytes(raw)
        source = source_index.open_source(self.path)
        inc = incremental_rtl.analyze(source, cache)
        full = incremental_rtl.analyze(source_index.open_source(self.path))
        self.assertEqual(incremental_rtl.projection(inc), incremental_rtl.projection(full))
        return inc["stats"]

    def test_single_module_change_updates_only_that_unit(self):
        cache = incremental_rtl.UnitCache()
        self.assertEqual(self.run_both(A + B + C, cache)["recomputed"], 3)
        self.assertEqual(self.run_both(A + B + C, cache)["reused"], 3)
        # Edit the middle module so later units shift in bytes and lines.
        b2 = B.replace(b"assign q = p;", b"assign q = ~p;\n  wire extra;")
        stats = self.run_both(A + b2 + C, cache)
        self.assertEqual((stats["recomputed"], stats["reused"]), (1, 2))

    def test_comment_only_edit_and_revert(self):
        cache = incremental_rtl.UnitCache()
        self.run_both(A + B + C, cache)
        stats = self.run_both(A + b"// note\n" + B + C, cache)
        self.assertEqual(stats["reused"], 3)  # comment is outside every unit
        c2 = C.replace(b"s = ~r", b"s = ~r; // c")
        self.assertEqual(self.run_both(A + B + c2, cache)["recomputed"], 1)
        self.assertEqual(self.run_both(A + B + C, cache)["recomputed"], 0)

    def test_changed_unit_never_served_from_stale_entry(self):
        cache = incremental_rtl.UnitCache()
        self.run_both(A + B + C, cache)
        c2 = C.replace(b"~r", b"r")
        self.path.write_bytes(A + B + c2)
        result = incremental_rtl.analyze(source_index.open_source(self.path), cache)
        self.assertEqual(result["stats"]["recomputed"], 1)
        self.assertNotEqual(result["units"][2]["digest"], incremental_rtl.analyze(
            self._write(A + B + C))["units"][2]["digest"])

    def _write(self, raw):
        self.path.write_bytes(raw)
        return source_index.open_source(self.path)

    def test_error_and_preprocessing_units_are_not_cached(self):
        cache = incremental_rtl.UnitCache()
        bad = b"module bad(input x; endmodule\n"
        for _ in range(2):
            stats = self.run_both(A + bad + C, cache)
        self.assertEqual((stats["recomputed"], stats["reused"]), (1, 2))
        self.assertEqual(len(cache.entries), 2)
        macro = b"`define W 4\nmodule m(input logic [`W-1:0] d);\nendmodule\n"
        cache2 = incremental_rtl.UnitCache()
        self.path.write_bytes(macro + C)
        with self.assertRaises(ValueError):  # unsupported: top-level directive
            incremental_rtl.analyze(source_index.open_source(self.path), cache2)
        self.assertEqual(len(cache2.entries), 0)
        inner = b"module m(input logic d);\n`ifdef X\n  wire w;\n`endif\nendmodule\n"
        self.path.write_bytes(inner + C)
        with self.assertRaises(ValueError):  # unsupported: directive inside a unit
            incremental_rtl.analyze(source_index.open_source(self.path), cache2)
        self.assertEqual(len(cache2.entries), 0)

    def test_changed_error_unit_is_reported_not_reused(self):
        cache = incremental_rtl.UnitCache()
        self.run_both(A + B + C, cache)
        self.path.write_bytes(A + b"module b(input x; endmodule\n" + C)
        result = incremental_rtl.analyze(source_index.open_source(self.path), cache)
        self.assertTrue(result["units"][1]["diagnostics"])
        self.assertEqual(result["stats"]["reused"], 2)

    def test_start_column_is_part_of_the_key(self):
        cache = incremental_rtl.UnitCache()
        self.run_both(A + B, cache)
        stats = self.run_both(A + b"  " + B, cache)
        self.assertEqual(stats["recomputed"], 1)


if __name__ == "__main__":
    unittest.main()
