import subprocess, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import datapath_numeric as d


class DatapathNumeric(unittest.TestCase):
    def test_d01_int8_sum_needs_18_bits(self):
        self.assertEqual(d.sum_of_products_width(8, 4), 18)
        v = [(-128, -128)] * 4
        self.assertEqual(d.check_sum_of_products(8, 4, 18, v)["mathValue"], 65536)
        r = d.check_sum_of_products(8, 4, 16, v)
        self.assertEqual((r["status"], r["overflow"]), ("fail", True))
        self.assertEqual(d.check_sum_of_products(8, 4, 18, v)["status"], "pass")

    def test_d02_nearest_even(self):
        self.assertEqual([d.round_shift_nearest_even(x, 1) for x in (3, 5, -3, -5)], [2, 2, -2, -2])
        self.assertEqual(d.round_shift_nearest_even(1, 1), 0)
        self.assertEqual(d.round_shift_nearest_even(7, 2), 2)

    def test_d03_saturate_vs_wrap(self):
        self.assertEqual(d.saturate(128, 8), 127)
        self.assertEqual(d.wrap(128, 8), -128)
        self.assertEqual(d.saturate(-129, 8), -128)

    def test_d05_nan_unknown(self):
        self.assertEqual(d.float_condition({"rounding": "rne"})["status"], "unknown")
        self.assertEqual(d.float_condition(None)["missing"], ["nan", "rounding"])
        self.assertEqual(d.float_condition({"nan": "x", "rounding": "rne"})["status"], "defined")

    def test_stage_table_unknown_width(self):
        rows = d.stage_table([{"id": "s1", "inputRefs": ["a", "b"], "outputRefs": []}], {"a": {"width": 8}})
        self.assertEqual(rows[0]["status"], "unknown")
        self.assertEqual(rows[0]["widths"], {"a": 8, "b": "unknown"})

    def test_invalid_inputs(self):
        for f in (lambda: d.signed_range(0), lambda: d.round_shift_nearest_even(1, 0),
                  lambda: d.sum_of_products_width(8, 0)):
            with self.assertRaises(ValueError):
                f()

    def test_viewer_radix(self):
        js = ("import {formatNumeric as f} from './viewer/datapath-numeric.mjs';"
              "console.log([f(-128,8,'hex'),f(255,8,'signed'),f(-1,8,'unsigned'),f(64,8,'real',6),"
              "f(300,8,'hex'),f(null,8,'hex'),f(1,8,'bin')].join('|'))")
        out = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "0x80|-1|255|1|unknown|unknown|unknown")


if __name__ == "__main__":
    unittest.main()
