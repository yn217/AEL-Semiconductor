import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import csr_model as csr


class RegisterMapRules(unittest.TestCase):
    def test_field_width_and_range_checks(self):
        self.assertEqual(csr.field_width(dict(lsb=0, msb=0)), 1)
        self.assertEqual(csr.field_width(dict(lsb=4, msb=11)), 8)
        self.assertIsNone(csr.field_width(dict(lsb=5, msb=4)))
        self.assertIsNone(csr.field_width(dict(lsb=0)))
        codes = [f["code"] for f in csr.check_register(8, [dict(name="A", lsb=4, msb=8, access="RW", reset=0),
                                                            dict(name="B", lsb=4, msb=5, access="RW", reset=0)])]
        self.assertIn("OUT_OF_RANGE", codes)
        self.assertIn("OVERLAP", codes)

    def test_array_address(self):
        for i in range(3):
            self.assertEqual(csr.array_address(0x1000, 0x10, 0x8, 3, i)["address"], 0x1010 + 8 * i)
        self.assertEqual(csr.array_address(0, 4, None, 1, 0)["address"], 4)
        self.assertEqual(csr.array_address(0, 4, None, 2, 1)["status"], "unknown")
        self.assertEqual(csr.array_address(0x100, 0, None, 3, 2), dict(status="unknown", address=None, reason="stride not specified"))
        for bad in (dict(index=3), dict(index=-1), dict(count=0), dict(stride=-4), dict(base=None)):
            args = dict(base=0, offset=0, stride=4, count=3, index=0)
            args.update(bad)
            with self.assertRaises(ValueError):
                csr.array_address(**args)

    def test_unspecified_bits_not_reserved(self):
        f = csr.check_register(8, [dict(name="A", lsb=0, msb=0, access="RW", reset=0)])
        gap = [x for x in f if x["code"] == "UNSPECIFIED_BITS"][0]
        self.assertEqual(gap["bits"], list(range(1, 8)))
        self.assertFalse(any("RESERVED" in x["code"] for x in f))

    def test_w1c_w1s_and_byte_enable(self):
        fields = [dict(name="C", lsb=0, msb=7, access="W1C"), dict(name="S", lsb=8, msb=15, access="W1S")]
        r = csr.sw_write(16, fields, 0xF0F0, 0x00FF, 0b11)
        self.assertEqual((r[0]["next"], r[1]["next"]), (0xF0 & ~0xFF, 0xF0 | 0x00))
        r = csr.sw_write(16, fields, 0xF0F0, 0xFFFF, 0b10)
        self.assertEqual((r[0]["next"], r[0]["status"], r[1]["next"]), (0xF0, "held", 0xFF))

    def test_rc_clear_time_must_be_stated(self):
        self.assertEqual(csr.rc_read(5, "read_accept"), dict(status="resolved", returned=5, next=0, clearAt="read_accept"))
        r = csr.rc_read(5, None)
        self.assertEqual((r["status"], r["next"], r["returned"]), ("unknown", None, 5))
        with self.assertRaises(ValueError):
            csr.rc_read(-1, "x")
        with self.assertRaises(ValueError):
            csr.rc_read(1, "")

    def test_concurrent_updates_from_same_pre(self):
        self.assertEqual(csr.concurrent_update(1, {"sw": None, "hw": None})["next"], 1)
        self.assertEqual(csr.concurrent_update(1, {"sw": 0, "hw": None})["next"], 0)
        self.assertEqual(csr.concurrent_update(1, {"sw": 1, "hw": 1})["status"], "resolved")
        r = csr.concurrent_update(1, {"sw": 0, "hw": 1, "reset": 0})
        self.assertEqual((r["status"], r["next"]), ("undefined", None))
        r = csr.concurrent_update(1, {"sw": 0, "hw": 1}, order=["hw", "sw"])
        self.assertEqual((r["next"], r["priority"]), (1, "hw"))
        r = csr.concurrent_update(1, {"sw": 0, "hw": 1, "reset": 0}, order=["hw", "sw"])
        self.assertEqual(r["status"], "undefined")
        with self.assertRaises(ValueError):
            csr.concurrent_update(1, {"sw": -1})


if __name__ == "__main__":
    unittest.main()
