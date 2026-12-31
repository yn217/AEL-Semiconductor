"""#183 / L08: CSR field semantics on small fixtures (docs/37 §8.5 CSR-D01..D05 and CSR-AT-01..04). Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import csr_model as csr

# docs/37 §5: 32-bit STATUS, bit0 IRQ_PENDING W1C, bits [31:1] unspecified (never inferred as reserved).
SPEC = dict(anchorRef="ANC-CSR-STATUS", span=dict(startLine=10, endLine=12))
STATUS = [dict(name="IRQ_PENDING", lsb=0, msb=0, access="W1C", reset=0, **SPEC)]


def codes(findings):
    return [f["code"] for f in findings]


class CsrModel(unittest.TestCase):
    def test_disabled_byte_lanes_hold_even_when_access_is_unknown(self):
        field = dict(lsb=0, msb=7, access="unknown")
        row = csr.sw_write(16, [field], 0x1234, 0xffff, byte_enable=2)[0]
        self.assertEqual((row["status"], row["next"]), ("held", 0x34))
        self.assertEqual(csr.sw_write(16, [field], 0x1234, 0xffff, byte_enable=1)[0]["status"], "unknown")

    def test_masked_reset_never_fills_unknown_bits(self):
        field = dict(name='F', lsb=0, msb=3, access='RW', resetValue=0b1011, resetKnownMask=0b0101)
        self.assertIn('RESET_PARTIAL', [f['code'] for f in csr.check_register(8, [field])])
        result = csr.same_edge_update(8, field, 15, reset=True)
        self.assertEqual((result['status'], result['next'], result['resetKnownMask'], result['resetValue']),
                         ('undefined', None, 0b0101, 0b0001))
        known = csr.same_edge_update(8, dict(field, resetKnownMask=15), 0, reset=True)
        self.assertEqual(known['next'], 11)

    def test_reset_must_fit_field_width(self):
        field = dict(lsb=2, msb=4, access="RW", reset=8)
        result = csr.same_edge_update(8, field, 0, reset=True)
        self.assertEqual((result["status"], result["next"]), ("undefined", None))

    def test_d01_w1c_versus_hw_set_without_a_priority_is_undefined(self):
        result = csr.sw_hw_race(1, sw_clear=True, hw_set=True)
        self.assertEqual((result["status"], result["next"]), ("undefined", None))

    def test_d02_provisional_hw_set_priority(self):
        self.assertEqual(csr.sw_hw_race(1, True, True, "hw_set")["next"], 1)       # old=1, clear=1, set=1 -> 1
        self.assertEqual(csr.sw_hw_race(1, True, True, "sw_clear")["next"], 0)
        self.assertEqual(csr.sw_hw_race(0, False, True)["next"], 1)
        self.assertEqual(csr.sw_hw_race(1, True, False)["next"], 0)
        self.assertEqual(csr.sw_hw_race(1, False, False)["next"], 1)
        with self.assertRaises(ValueError):
            csr.sw_hw_race(1, True, True, "whoever")

    def test_d03_byte_enable_outside_the_field_keeps_the_bit(self):
        fields = [dict(name="A", lsb=0, msb=0, access="W1C", reset=1), dict(name="B", lsb=8, msb=8, access="W1C", reset=1)]
        out = {r["name"]: r for r in csr.sw_write(32, fields, old=0x101, data=0x101, byte_enable=0b0010)}
        self.assertEqual((out["A"]["next"], out["A"]["status"]), (1, "held"))          # lane 0 not enabled: not cleared
        self.assertEqual((out["B"]["next"], out["B"]["status"]), (0, "updated"))       # lane 1 enabled
        self.assertEqual(csr.sw_write(32, STATUS, 1, 1, byte_enable=0b0001)[0]["next"], 0)

    def test_partial_byte_enable_inside_one_field_only_touches_enabled_lanes(self):
        wide = [dict(name="W", lsb=4, msb=11, access="W1C", reset=0xFF), dict(name="S", lsb=16, msb=23, access="W1S", reset=0)]
        out = {r["name"]: r["next"] for r in csr.sw_write(32, wide, old=0x00000FF0, data=0xFFFFFFFF, byte_enable=0b0001)}
        self.assertEqual(out["W"], 0xF0)       # bits 4..7 (lane 0) cleared, bits 8..11 (lane 1) kept
        self.assertEqual(out["S"], 0)          # lane 2 not enabled: not set
        rw = [dict(name="R", lsb=4, msb=11, access="RW", reset=0)]
        self.assertEqual(csr.sw_write(32, rw, old=0xFF0, data=0x000, byte_enable=0b0001)[0]["next"], 0xF0)

    def test_access_types(self):
        fields = [dict(name=n, lsb=i * 4, msb=i * 4 + 3, access=a, reset=0)
                  for i, (n, a) in enumerate((("RW", "RW"), ("RO", "RO"), ("W1C", "W1C"), ("W1S", "W1S"), ("WO", "WO"), ("RC", "RC")))]
        out = {r["name"]: r["next"] for r in csr.sw_write(32, fields, old=0x00FFFFFF, data=0x00F0F0F0 | 0x0F0F0F0F & 0)}
        # nibbles from the LSB: RW<-0, RO keeps F, W1C: F&~F=0, W1S: F|F=F... check each from the formulas
        old, data = 0x00FFFFFF, 0x00F0F0F0
        expected = {"RW": (data >> 0) & 0xF, "RO": 0xF, "W1C": 0xF & ~((data >> 8) & 0xF) & 0xF,
                    "W1S": (0xF | (data >> 12) & 0xF) & 0xF, "WO": (data >> 16) & 0xF, "RC": 0xF}
        for name, value in expected.items():
            self.assertEqual(out[name], value, name)

    def test_unknown_access_updates_nothing_and_is_reported(self):
        field = dict(name="X", lsb=0, msb=3, access="BOGUS", reset=0, **SPEC)
        row = csr.sw_write(8, [field], old=0xF, data=0)[0]
        self.assertEqual((row["status"], row["next"]), ("unknown", None))
        self.assertIn("UNKNOWN_ACCESS", codes(csr.check_register(8, [field])))

    def test_d04_reset_unknown_is_not_zero(self):
        unknown = codes(csr.check_register(8, [dict(name="U", lsb=0, msb=3, access="RW")]))
        zero = codes(csr.check_register(8, [dict(name="Z", lsb=0, msb=3, access="RW", reset=0)]))
        self.assertIn("RESET_UNKNOWN", unknown)
        self.assertNotIn("RESET_UNKNOWN", zero)
        self.assertIn("RESET_OUT_OF_RANGE", codes(csr.check_register(8, [dict(name="Z", lsb=0, msb=3, access="RW", reset=16)])))

    def test_d05_declared_alias_versus_accidental_overlap(self):
        base = dict(name="CTRL", lsb=0, msb=3, access="RW", reset=0)
        alias = dict(name="CTRL_ALIAS", lsb=0, msb=3, access="RW", reset=0, aliasOf="CTRL")
        accident = dict(name="OTHER", lsb=2, msb=5, access="RW", reset=0)
        self.assertEqual([c for c in codes(csr.check_register(8, [base, alias])) if "ALIAS" in c or c == "OVERLAP"], ["DECLARED_ALIAS"])
        self.assertIn("OVERLAP", codes(csr.check_register(8, [base, accident])))

    def test_unspecified_bits_are_never_called_reserved_and_findings_return_to_the_source(self):
        findings = csr.check_register(32, STATUS)
        gap = next(f for f in findings if f["code"] == "UNSPECIFIED_BITS")
        self.assertEqual(gap["bits"], list(range(1, 32)))
        self.assertNotIn("RESERVED", codes(findings))
        bad = dict(name="BAD", lsb=30, msb=33, access="RW", reset=0, **SPEC)
        finding = next(f for f in csr.check_register(32, [bad]) if f["code"] == "OUT_OF_RANGE")
        self.assertEqual((finding["anchorRef"], finding["span"]["startLine"]), ("ANC-CSR-STATUS", 10))
        self.assertEqual(csr.sw_write(32, STATUS, 1, 1)[0]["anchorRef"], "ANC-CSR-STATUS")

    def test_bad_ranges_and_widths(self):
        self.assertEqual(codes(csr.check_register(0, [])), ["BAD_WIDTH"])
        self.assertIn("BAD_RANGE", codes(csr.check_register(8, [dict(name="R", lsb=4, msb=2, access="RW", reset=0)])))
        self.assertIn("BAD_RANGE", codes(csr.check_register(8, [dict(name="R", lsb="0", msb=2, access="RW", reset=0)])))

    def test_review_boundaries(self):
        f = lambda n, l, m, **kw: dict(name=n, lsb=l, msb=m, access="RW", reset=0, **kw)
        c = lambda w, fs: codes(csr.check_register(w, fs))
        self.assertNotIn("OVERLAP", c(8, [f("A", 0, 3), f("B", 4, 7)]))                    # adjacent: no overlap
        self.assertIn("OVERLAP", c(8, [f("A", 0, 3), f("B", 3, 7)]))                       # one shared bit
        self.assertIn("OVERLAP", c(8, [f("B", 3, 7), f("A", 0, 3)]))
        self.assertIn("DECLARED_ALIAS", c(8, [f("A", 0, 3), f("B", 0, 3, aliasOf="A")]))
        self.assertIn("DECLARED_ALIAS", c(8, [f("B", 0, 3, aliasOf="A"), f("A", 0, 3)]))   # either declaration order
        self.assertIn("ALIAS_RANGE_MISMATCH", c(8, [f("A", 0, 3), f("B", 0, 7, aliasOf="A")]))
        self.assertIn("ALIAS_TARGET_MISSING", c(8, [f("B", 0, 3, aliasOf="Z")]))
        self.assertIn("DUPLICATE_NAME", c(8, [f("A", 0, 1), f("A", 4, 5)]))
        self.assertIn("MISSING_NAME", c(8, [dict(lsb=0, msb=3, access="RW", reset=0), dict(lsb=2, msb=5, access="RW", reset=0)]))
        self.assertNotIn("OUT_OF_RANGE", c(8, [f("A", 0, 7)]))                              # msb == width-1 is legal
        self.assertIn("OUT_OF_RANGE", c(8, [f("A", 0, 8)]))                                 # msb == width is not
        self.assertIn("RESET_UNKNOWN", c(8, [dict(name="A", lsb=0, msb=3, access="RW", reset=None)]))
        self.assertNotIn("UNSPECIFIED_BITS", c(8, [f("A", 0, 7)]))
        self.assertIn("ALIAS_TARGET_MISSING", c(8, [f("B", 0, 3, aliasOf=[1])]))             # unhashable target: finding, no crash
        self.assertEqual(c(1024, [f("A", 0, 1023)]), [])
        self.assertEqual(c(1025, []), ["BAD_WIDTH"])
        self.assertEqual(c(True, []), ["BAD_WIDTH"])

    def test_partial_lanes_for_widths_that_are_not_byte_multiples_and_rc(self):
        w12 = [dict(name="W", lsb=4, msb=11, access="W1C", reset=0xFF)]
        self.assertEqual(csr.sw_write(12, w12, 0xFF0, 0xFFF, 0b01)[0]["next"], 0xF0)       # lane 1 holds bits 8..11
        self.assertEqual(csr.sw_write(12, w12, 0xFF0, 0xFFF, 0b11)[0]["next"], 0)           # 2 lanes needed for 12 bits
        w20 = [dict(name="W", lsb=16, msb=19, access="RW", reset=0)]
        self.assertEqual(csr.sw_write(20, w20, 0, 0xF0000, 0b100)[0]["next"], 0xF)          # lane 2 (bits 16..19)
        rc = [dict(name="R", lsb=0, msb=3, access="RC", reset=0)]
        self.assertEqual(csr.sw_write(8, rc, 0xF, 0)[0]["status"], "held")
        self.assertEqual(csr.sw_write(8, rc, 0xF, 0)[0]["next"], 0xF)

    def test_sw_write_refuses_inputs_it_would_otherwise_guess_at(self):
        ok = [dict(name="A", lsb=0, msb=3, access="RW", reset=0)]
        for kwargs in (dict(width=8, fields=[dict(name="A", lsb=4, msb=11, access="RW")], old=0, data=0),
                       dict(width=8, fields=ok, old=0, data=-1), dict(width=8, fields=ok, old=0x1FF, data=0),
                       dict(width=8, fields=ok, old=0, data=0, byte_enable=-1),
                       dict(width=8, fields=ok, old=0, data=0, byte_enable=True),
                       dict(width=8, fields=ok, old=0, data=0, byte_enable=2),
                       dict(width=8, fields=[dict(name="A", lsb=4, msb=2, access="RW")], old=0, data=0),
                       dict(width=1 << 20, fields=ok, old=0, data=0)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                csr.sw_write(**kwargs)
        for bad in ("0", 2, None):
            with self.assertRaises(ValueError):
                csr.sw_hw_race(bad, True, False)

    def test_same_edge_update_derives_sw_hw_reset_from_the_same_pre(self):
        f = dict(name="F", lsb=4, msb=7, access="RW", reset=0x5)
        old = 0xA3                                   # field pre = 0xA
        sw = dict(data=0x30)                         # field next from SW = 0x3
        r = csr.same_edge_update(8, f, old, sw=sw)
        self.assertEqual((r["status"], r["pre"], r["next"], r["display"]), ("resolved", 0xA, 0x3, 0x3))
        self.assertEqual(csr.same_edge_update(8, f, old)["next"], 0xA)                     # nobody updates: hold pre
        self.assertEqual(csr.same_edge_update(8, f, old, sw=sw, hw=0x3)["status"], "resolved")   # agree
        r = csr.same_edge_update(8, f, old, sw=sw, hw=0x9, reset=True)
        self.assertEqual((r["status"], r["next"], r["display"], r["sources"]), ("undefined", None, None, ["hw", "reset", "sw"]))
        r = csr.same_edge_update(8, f, old, sw=sw, hw=0x9, reset=True, order=["reset", "hw", "sw"])
        self.assertEqual((r["status"], r["next"], r["priority"]), ("resolved", 0x5, "reset"))
        r = csr.same_edge_update(8, f, old, sw=sw, hw=0x9, order=["hw"])
        self.assertEqual((r["status"], r["display"]), ("undefined", None))                 # order must cover every source

    def test_same_edge_sw_w1c_uses_pre_not_hw_result(self):
        f = dict(name="P", lsb=0, msb=0, access="W1C", reset=0)
        r = csr.same_edge_update(8, f, 1, sw=dict(data=1), hw=1)
        self.assertEqual((r["status"], r["sources"]), ("undefined", ["hw", "sw"]))        # SW 1->0, HW set 1: no priority
        self.assertEqual(csr.same_edge_update(8, f, 1, sw=dict(data=1), hw=1, order=["hw", "sw"])["next"], 1)
        self.assertEqual(csr.same_edge_update(16, f, 1, sw=dict(data=1, byte_enable=0b10), hw=1)["next"], 1)  # SW lane off

    def test_same_edge_unknown_reset_access_and_bad_input_are_not_guessed(self):
        f = dict(name="F", lsb=0, msb=3, access="RW")
        r = csr.same_edge_update(8, f, 0xF, reset=True)
        self.assertEqual((r["status"], r["next"]), ("undefined", None))
        self.assertEqual(r["reason"], "reset value unknown or outside field width")
        self.assertEqual(csr.same_edge_update(8, f, 0xF, reset=False)["next"], 0xF)
        self.assertEqual(csr.same_edge_update(8, dict(f, reset=None), 0xF, reset=True)["status"], "undefined")
        r = csr.same_edge_update(8, dict(f, access="BOGUS"), 0xF, sw=dict(data=0))
        self.assertEqual((r["status"], r["next"]), ("undefined", None))
        for kwargs in (dict(width=8, field=f, old=0x1FF), dict(width=8, field=dict(f, msb=9), old=0),
                       dict(width=8, field=f, old=0, hw=16), dict(width=8, field=f, old=0, hw=-1)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                csr.same_edge_update(**kwargs)

    def test_same_edge_result_is_the_only_value_shown_and_unresolved_has_none(self):
        f = dict(name="F", lsb=0, msb=3, access="RW", reset=0)
        for r in (csr.same_edge_update(8, f, 5, sw=dict(data=1), hw=2),
                  csr.same_edge_update(8, dict(f, reset=None), 5, reset=True)):
            self.assertIsNone(r["display"])
            self.assertIsNone(r["next"])

    def test_w1c_or_w1s_write_of_zero_is_held_and_does_not_race_with_hw(self):
        w1c = dict(name="P", lsb=0, msb=0, access="W1C", reset=0)
        self.assertEqual(csr.sw_write(8, [w1c], 1, 0)[0]["status"], "held")
        r = csr.same_edge_update(8, w1c, 1, sw=dict(data=0), hw=1)
        self.assertEqual((r["status"], r["next"], r["sources"]), ("resolved", 1, ["hw"]))
        w1s = dict(name="S", lsb=0, msb=0, access="W1S", reset=0)
        self.assertEqual(csr.same_edge_update(8, w1s, 0, sw=dict(data=0), hw=1)["next"], 1)

    def test_reset_wider_than_field_is_undefined_not_resolved(self):
        f = dict(name="N", lsb=0, msb=3, access="RW", reset=99)
        self.assertIn("RESET_OUT_OF_RANGE", codes(csr.check_register(8, [f])))
        r = csr.same_edge_update(8, f, 0, reset=True)
        self.assertEqual((r["status"], r["next"], r["display"]), ("undefined", None, None))

    def test_rc_placeholder_clear_time_is_unknown_not_stated(self):
        for label in ("unknown", "TBD", "undefined"):
            with self.subTest(label=label):
                r = csr.rc_read(5, label)
                self.assertEqual((r["status"], r["next"], r["returned"]), ("unknown", None, 5))
        self.assertEqual(csr.rc_read(5, "read_accept")["next"], 0)


if __name__ == "__main__":
    unittest.main()
