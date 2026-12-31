import subprocess
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import datapath_numeric as dn

d = dn
ROOT = Path(__file__).resolve().parents[2]


class NumericTests(unittest.TestCase):
    def test_minimum_negative_width_and_invalid_vectors(self):
        self.assertEqual(dn.required_width(-2, -2), (2, True))
        self.assertEqual(dn.required_width(-1, -1), (1, True))
        with self.assertRaises(ValueError):
            dn.signed_range(8, None)
        for values in ([], [(128, 1)], [(True, 1)], None, 5):
            self.assertEqual(dn.check_sum_of_products(8, 1, 16, values, True, True)["status"], "unknown")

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
        for op in ("add", "sub", "mul", "shl", "shr", "neg", "clz"):
            self.assertEqual(dn.bits_operation_status(op)["status"], "unevaluated")
            self.assertEqual(dn.bits_operation_status(op, "ref@1")["status"], "external-oracle")

    def test_stage_separation(self):
        r = dn.stage_values(65536, [dict(name="p", width=16, signed=True, overflow="wrap"),
                                    dict(name="s", width=18, signed=True, overflow="wrap")])
        self.assertEqual(r["mathValue"], 65536)
        self.assertEqual(r["stages"][0]["value"], 0)
        bad = dn.stage_values(1, [dict(name="x", width=8, signed=True)])
        self.assertEqual(bad["stages"][0]["status"], "unknown")

    def test_stage_rounding_and_unresolved_tail(self):
        stages = [dict(name="q", width=8, signed=True, overflow="wrap", rightShift=1, rounding="nearest_even"),
                  dict(name="unknown", width=8, signed=True, rightShift=1),
                  dict(name="tail", width=8, signed=True, overflow="wrap")]
        result = dn.stage_values(-5, stages)
        self.assertEqual(result["mathValue"], -5)
        self.assertEqual(result["stages"][0]["value"], -2)
        self.assertEqual([s["status"] for s in result["stages"]], ["ok", "unknown", "unevaluated"])

class DatapathNumeric(unittest.TestCase):
    def test_d01_int8_sum_needs_18_bits(self):
        self.assertEqual(d.sum_of_products_width(8, 4, True), 18)
        v = [(-128, -128)] * 4
        self.assertEqual(d.check_sum_of_products(8, 4, 18, v, True, True)["mathValue"], 65536)
        r = d.check_sum_of_products(8, 4, 16, v, True, True)
        self.assertEqual((r["status"], r["overflow"]), ("fail", True))
        self.assertEqual(d.check_sum_of_products(8, 4, 18, v, True, True)["status"], "pass")

    def test_d02_nearest_even(self):
        self.assertEqual([d.round_shift_nearest_even(x, 1) for x in (3, 5, -3, -5)], [2, 2, -2, -2])
        self.assertEqual(d.round_shift_nearest_even(1, 1), 0)
        self.assertEqual(d.round_shift_nearest_even(7, 2), 2)

    def test_d03_saturate_vs_wrap(self):
        self.assertEqual(d.saturate(128, 8, True), 127)
        self.assertEqual(d.wrap(128, 8, True), -128)
        self.assertEqual(d.saturate(-129, 8, True), -128)
        self.assertEqual(d.saturate(300, 8, False), 255)
        self.assertEqual(d.wrap(300, 8, False), 44)

    def test_saturate_and_wrap_require_explicit_signedness(self):
        with self.assertRaises(TypeError):
            d.saturate(128, 8)
        with self.assertRaises(TypeError):
            d.wrap(128, 8)
        with self.assertRaises(TypeError):
            d.signed_range(8)

    def test_d05_nan_unknown(self):
        sup = {"special_values": ("nan",), "ftz": ("off",), "rounding": ("rne",)}
        self.assertEqual(d.float_condition({"nan": "nan", "ftz": "off", "rounding": "rne"}, sup)["status"], "ok")
        self.assertEqual(d.float_condition({"rounding": "rne"}, sup)["status"], "unknown")
        self.assertEqual(d.float_condition(None, sup)["status"], "unknown")
        self.assertEqual(d.float_condition({"nan": "x", "rounding": "rne"}, sup)["status"], "unknown")
        self.assertEqual(d.float_condition({"nan": "nan", "ftz": "off", "rounding": "rne"}, None)["status"], "unknown")

    def test_float_outside_adopted_scope_is_unknown(self):
        sup = {"special_values": ("nan",), "ftz": ("off",), "rounding": ("rne",)}
        for bad in ({"nan": "bogus", "ftz": "off", "rounding": "rne"},
                    {"nan": "nan", "ftz": "on", "rounding": "rne"},
                    {"nan": "nan", "ftz": "off", "rounding": "bogus"}):
            self.assertEqual(d.float_condition(bad, sup)["status"], "unknown", bad)
        self.assertEqual(d.float_condition({"nan": "bogus", "rounding": "bogus"}, sup)["status"], "unknown")

    def test_sum_width_matches_mac_value_range(self):
        for a_w in (1, 4, 8, 16):
            for terms in (1, 2, 4, 5, 31):
                for signed in (True, False):
                    mac = dn.mac_required_width(a_w, signed, a_w, signed, terms)
                    expected = mac["sumWidth"] if mac["sumSigned"] else mac["sumWidth"] + 1
                    self.assertEqual(d.sum_of_products_width(a_w, terms, signed), expected, (a_w, terms, signed))

    def test_sum_width_unsigned_is_one_bit_wider_than_unsigned_mac(self):
        self.assertEqual(d.sum_of_products_width(8, 4, False), 19)
        mac = dn.mac_required_width(8, False, 8, False, 4)
        self.assertEqual((mac["sumWidth"], mac["sumSigned"]), (18, False))

    def test_sum_of_products_unknown_when_vector_inconsistent(self):
        self.assertEqual(d.check_sum_of_products(8, 1, 32, [(1000, 1000), (1, 1)], True, True)["status"], "unknown")
        self.assertEqual(d.check_sum_of_products(8, 2, 32, [(1, 1)], True, True)["status"], "unknown")
        self.assertEqual(d.check_sum_of_products(8, 1, 32, [(1, 1, 1)], True, True)["status"], "unknown")
        self.assertEqual(d.check_sum_of_products(8, 1, 32, [(1, 1)], True, True)["status"], "pass")

    def test_sum_of_products_unknown_when_signedness_or_width_missing(self):
        v = [(1, 1)]
        for signed in (None, "yes", 1):
            self.assertEqual(d.check_sum_of_products(8, 1, 32, v, signed, True)["status"], "unknown", signed)
            self.assertEqual(d.check_sum_of_products(8, 1, 32, v, True, signed)["status"], "unknown", signed)
        self.assertEqual(d.check_sum_of_products(8, 1, 32, v, None, None)["status"], "unknown")
        self.assertEqual(d.check_sum_of_products(None, 1, 32, v, True, True)["status"], "unknown")
        self.assertEqual(d.check_sum_of_products(8, 1, None, v, True, True)["status"], "unknown")
        self.assertEqual(d.check_sum_of_products(8, None, 32, v, True, True)["status"], "unknown")

    def test_accumulator_signedness_is_explicit(self):
        v = [(200, 200)] * 4
        self.assertEqual(d.check_sum_of_products(8, 4, 18, v, False, None)["status"], "unknown")
        signed_acc = d.check_sum_of_products(8, 4, 18, v, False, True)
        self.assertEqual((signed_acc["status"], signed_acc["overflow"]), ("fail", True))
        unsigned_acc = d.check_sum_of_products(8, 4, 19, v, False, False)
        self.assertEqual((unsigned_acc["status"], unsigned_acc["overflow"]), ("pass", False))

    def test_sum_of_products_unsigned_operands(self):
        v = [(200, 200)] * 4
        self.assertEqual(d.check_sum_of_products(8, 4, 19, v, False, False)["status"], "pass")
        r = d.check_sum_of_products(8, 4, 18, v, False, False)
        self.assertEqual((r["status"], r["requiredWidth"], r["overflow"]), ("fail", 19, False))
        self.assertEqual(d.check_sum_of_products(8, 4, 19, [(256, 1)], False, False)["status"], "unknown")
        self.assertEqual(d.check_sum_of_products(8, 4, 19, [(-1, 1)] * 4, False, False)["status"], "unknown")

    def test_sum_of_products_rejects_invalid_structure(self):
        with self.assertRaises(ValueError):
            d.check_sum_of_products(8, 0, 32, [], True, True)
        with self.assertRaises(ValueError):
            d.check_sum_of_products(0, 1, 32, [(1, 1)], True, True)
        with self.assertRaises(ValueError):
            d.check_sum_of_products(8, 1, 0, [(1, 1)], True, True)

    def test_error_metrics_judge_maximum_not_mean(self):
        pairs = [(0, 0)] * 9 + [(10, 0)]
        self.assertEqual(d.check_error("abs", pairs, 5)["status"], "fail")
        self.assertEqual(d.check_error("abs", pairs, 10)["status"], "pass")
        self.assertEqual(d.check_error("abs", [(3, 3)], 0)["status"], "pass")
        self.assertEqual(d.check_error("abs", [(4, 3)], 0)["status"], "fail")

    def test_relative_error_with_zero_reference_is_unknown(self):
        self.assertEqual(d.check_error("rel", [(101, 100)], Fraction(1, 50))["status"], "pass")
        self.assertEqual(d.check_error("rel", [(102, 100)], Fraction(1, 50))["status"], "pass")
        self.assertEqual(d.check_error("rel", [(103, 100)], Fraction(1, 50))["status"], "fail")
        self.assertEqual(d.check_error("rel", [(1, 0)], 1)["status"], "unknown")
        self.assertEqual(d.check_error("rel", [(-99, -100)], Fraction(1, 50))["maxError"], Fraction(1, 100))

    def test_ulp_and_bit_exact(self):
        self.assertEqual(d.check_error("ulp", [(5, 3)], 1, ulp=2)["status"], "pass")
        self.assertEqual(d.check_error("ulp", [(6, 3)], 1, ulp=2)["status"], "fail")
        self.assertEqual(d.check_error("ulp", [(6, 3)], 1)["status"], "unknown")
        self.assertEqual(d.check_error("bit_exact", [(7, 7)], None)["status"], "pass")
        self.assertEqual(d.check_error("bit_exact", [(7, 6)], None)["status"], "fail")
        self.assertEqual(d.check_error("bit_exact", [(7, 7)], 0)["status"], "unknown")

    def test_error_inputs_outside_definition_are_unknown(self):
        self.assertEqual(d.check_error("mean", [(1, 1)], 1)["status"], "unknown")
        self.assertEqual(d.check_error("abs", [], 1)["status"], "unknown")
        self.assertEqual(d.check_error("abs", [(1.5, 1)], 1)["status"], "unknown")
        self.assertEqual(d.check_error("abs", [(1, 1)], -1)["status"], "unknown")
        self.assertEqual(d.check_error("abs", [(1, 1)], True)["status"], "unknown")
        self.assertEqual(d.check_error("abs", [(1, 1)], None)["status"], "unknown")

    def test_stage_table_unknown_width(self):
        rows = d.stage_table([{"id": "s1", "inputRefs": ["a", "b"], "outputRefs": []}], {"a": {"width": 8}})
        self.assertEqual(rows[0]["status"], "unknown")
        self.assertEqual(rows[0]["widths"], {"a": 8, "b": "unknown"})

    def test_invalid_inputs(self):
        for f in (lambda: d.signed_range(0, True), lambda: d.round_shift_nearest_even(1, 0),
                  lambda: d.sum_of_products_width(8, 0, True)):
            with self.assertRaises(ValueError):
                f()

    def test_float_profile_differences(self):
        sup = {"special_values": ("nan",), "ftz": ("off",), "rounding": ("rne",)}
        req = {"special_values": "nan", "ftz": "off", "rounding": "rne"}
        sup2 = {"special_values": ("nan", "inf"), "ftz": ("off", "on"), "rounding": ("rne", "rtz")}
        for k, v in (("special_values", "inf"), ("ftz", "on"), ("rounding", "rtz")):
            r = dn.check_float_profile(dict(req, **{k: v}), sup)
            self.assertEqual(r["status"], "unknown")
            self.assertIn(k, r["reason"])
            self.assertEqual(dn.check_float_profile(dict(req, **{k: v}), sup2)["status"], "ok")
        self.assertEqual(dn.check_float_profile(req, {})["status"], "unknown")
        self.assertEqual(dn.check_float_profile(req, {"ftz": ("off",)})["status"], "unknown")

    def test_ftz_scope_only_adopted_value(self):
        sup = {"special_values": ("nan",), "ftz": ("on",), "rounding": ("rne",)}
        req = {"special_values": "nan", "ftz": "on", "rounding": "rne"}
        self.assertEqual(dn.check_float_profile(req, sup)["status"], "ok")
        self.assertEqual(dn.check_float_profile(dict(req, ftz="off"), sup)["status"], "unknown")
        self.assertEqual(dn.check_float_profile(dict(req, ftz=None), sup)["status"], "unknown")

    def test_format_profile_differences_change_result(self):
        r8 = dn.mac_required_width(8, True, 8, True, 4)
        ru = dn.mac_required_width(8, False, 8, False, 4)
        self.assertNotEqual((r8["sumWidth"], r8["sumSigned"]), (ru["sumWidth"], ru["sumSigned"]))
        self.assertEqual((ru["sumWidth"], ru["sumSigned"]), (18, False))
        self.assertEqual(dn.mac_required_width(16, True, 8, True, 4)["productWidth"], 24)

    def test_boundary_overflow(self):
        self.assertFalse(dn.apply_overflow(127, 8, True, "saturate")["overflowed"])
        self.assertTrue(dn.apply_overflow(128, 8, True, "saturate")["overflowed"])
        self.assertFalse(dn.apply_overflow(-128, 8, True, "wrap")["overflowed"])
        self.assertEqual(dn.apply_overflow(True, 8, True, "wrap")["status"], "unknown")
        self.assertEqual(dn.apply_overflow(1, 0, True, "wrap")["status"], "unknown")

    def test_viewer_has_no_judgement_logic(self):
        src = (ROOT / "viewer/features/contracts/datapath-numeric.mjs").read_text(encoding="utf-8").lower()
        src = src.replace("roundingpoint", "")
        for word in ("saturat", "nearest", "ftz", "rounding", "overflow", "clamp", "math.round"):
            self.assertNotIn(word, src)

    def test_viewer_unknown_never_shown_as_value(self):
        js = ("import {traceRow as t,formatNumeric as f} from './viewer/features/contracts/datapath-numeric.mjs';"
              "const r=t({input:3,intermediate:null,expected:undefined,actual:999,width:8,signed:true,fractionbits:0},'signed');"
              "console.log([r.input,r.intermediate,r.expected,r.actual,f('abc',8,'hex'),f(1,0,'hex'),"
              "f(1,8,'real',-1),f(1,8,'real',1.5)].join('|'))")
        out = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "3|unknown|unknown|unknown|unknown|unknown|unknown|unknown")

    def test_viewer_radix(self):
        js = ("import {formatNumeric as f} from './viewer/features/contracts/datapath-numeric.mjs';"
              "console.log([f(-128,8,'hex'),f(255,8,'signed',0,true),f(-1,8,'unsigned'),f(64,8,'real',6,true),"
              "f(300,8,'hex'),f(null,8,'hex'),f(1,8,'bin')].join('|'))")
        out = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "0x80|-1|255|1|unknown|unknown|unknown")

if __name__ == "__main__":
    unittest.main()
