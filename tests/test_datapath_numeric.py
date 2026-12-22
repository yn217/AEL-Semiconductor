import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import datapath_numeric as dn

d = dn
ROOT = Path(__file__).resolve().parents[1]


class NumericTests(unittest.TestCase):
    def test_mac_int8(self):
        r = dn.mac_required_width(8, True, 8, True, 4)
        self.assertEqual(r["sumRange"][1], 65536)
        self.assertEqual((r["productWidth"], r["sumWidth"]), (16, 18))
        self.assertEqual(dn.wrap(65536, 16, True), 0)  # INT16 accumulation is wrong

    def test_mac_unknown(self):
        self.assertEqual(dn.mac_required_width(0, True, 8, True, 4)["status"], "unknown")
        self.assertEqual(dn.mac_required_width(8, None, 8, True, 4)["status"], "unknown")
        self.assertEqual(dn.mac_required_width(8, True, 8, True, 0)["status"], "unknown")

    def test_nearest_even(self):
        got = [dn.shift_right_nearest_even(v, 1) for v in (3, 5, -3, -5)]
        self.assertEqual(got, [2, 2, -2, -2])
        self.assertEqual(dn.shift_right_nearest_even(1, 1), 0)
        self.assertEqual(dn.shift_right_nearest_even(7, 2), 2)
        self.assertEqual(dn.divide_nearest_even(5, 3), 2)
        self.assertIsNone(dn.divide_nearest_even(5, 0))
        self.assertIsNone(dn.shift_right_nearest_even(5, -1))

    def test_saturate_vs_wrap(self):
        self.assertEqual(dn.apply_overflow(200, 8, True, "saturate")["value"], 127)
        self.assertEqual(dn.apply_overflow(200, 8, True, "wrap")["value"], -56)
        self.assertEqual(dn.apply_overflow(-200, 8, True, "saturate")["value"], -128)
        self.assertEqual(dn.apply_overflow(300, 8, False, "wrap")["value"], 44)
        self.assertFalse(dn.apply_overflow(5, 8, True, "wrap")["overflowed"])
        self.assertEqual(dn.apply_overflow(200, 8, True, None)["status"], "unknown")
        self.assertEqual(dn.apply_overflow(200, 8, True, "clamp")["status"], "unknown")

    def test_float_scope(self):
        sup = {"special_values": ("nan",), "ftz": ("off",), "rounding": ("rne",)}
        req = {"special_values": "nan", "ftz": "off", "rounding": "rne"}
        self.assertEqual(dn.check_float_profile(req, sup)["status"], "ok")
        self.assertEqual(dn.check_float_profile(dict(req, ftz="on"), sup)["status"], "unknown")
        self.assertEqual(dn.check_float_profile({"ftz": "off"}, sup)["status"], "unknown")
        self.assertEqual(dn.check_float_profile(req, None)["status"], "unknown")

    def test_bits_ops(self):
        self.assertEqual(dn.bits_operation_status("mul")["status"], "ok")
        self.assertEqual(dn.bits_operation_status("clz")["status"], "unevaluated")
        self.assertEqual(dn.bits_operation_status("clz", "ref@1")["status"], "external-oracle")

    def test_stage_separation(self):
        r = dn.stage_values(65536, [dict(name="p", width=16, signed=True, overflow="wrap"),
                                    dict(name="s", width=18, signed=True, overflow="wrap")])
        self.assertEqual(r["mathValue"], 65536)
        self.assertEqual(r["stages"][0]["value"], 0)
        bad = dn.stage_values(1, [dict(name="x", width=8, signed=True)])
        self.assertEqual(bad["stages"][0]["status"], "unknown")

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
        js = ("import {formatNumeric as f} from './viewer/features/contracts/datapath-numeric.mjs';"
              "console.log([f(-128,8,'hex'),f(255,8,'signed'),f(-1,8,'unsigned'),f(64,8,'real',6),"
              "f(300,8,'hex'),f(null,8,'hex'),f(1,8,'bin')].join('|'))")
        out = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "0x80|-1|255|1|unknown|unknown|unknown")

if __name__ == "__main__":
    unittest.main()
