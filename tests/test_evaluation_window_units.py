import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evaluation_window as ew

PVT = dict(process="TT", voltage="0.8V", temperature="25C")
CLK = dict(clockRef="clk0", frequency="1GHz")


def bound(**measurement):
    window = ew.make_window("W", snapshot_id="S1", profile_id="P1", pvt=PVT, clock=CLK, load="low", environment="soc")
    return ew.bind_measurement(window, dict(dict(warmup="0", start="0", end="1ms", includeIncomplete=True), **measurement))


class TimeUnits(unittest.TestCase):
    def test_each_time_keeps_its_own_unit(self):
        m = bound(warmup="10us")["measurement"]
        self.assertEqual(m["warmup"], dict(value="10", unit="us"))
        self.assertEqual(m["end"], dict(value="1", unit="ms"))

    def test_zero_needs_no_unit(self):
        self.assertEqual(bound(start=0)["measurement"]["start"], dict(value="0", unit=None))

    def test_bare_number_or_unknown_unit_is_unknown(self):
        for bad in ("10", "10 us", "10ps", "-1us", "1e3us", True):
            with self.subTest(value=bad):
                w = bound(warmup=bad)
                self.assertEqual(w["measurement"]["warmup"], "unknown")
                self.assertIn("measurement.warmup", w["missing"])
                self.assertFalse(w["fixed"])

    def test_start_must_precede_end(self):
        for start, end in (("1ms", "1000us"), ("2ms", "1ms"), ("0", "0")):
            with self.subTest(start=start, end=end):
                w = bound(start=start, end=end)
                self.assertIn("measurement.range (start must precede end)", w["missing"])
                self.assertFalse(w["fixed"])

    def test_start_before_end_across_units_is_fixed(self):
        w = bound(start="500ns", end="1us")
        self.assertTrue(w["fixed"])
        self.assertEqual(w["missing"], [])

    def test_equal_duration_in_other_unit_changes_key(self):
        self.assertNotEqual(bound(warmup="10us")["key"], bound(warmup="10000ns")["key"])


if __name__ == "__main__":
    unittest.main()
