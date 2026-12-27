import unittest

from sael.core.eda_report import compare


class PhysicalContextTest(unittest.TestCase):
    def test_clock_mode_corner_and_power_state_gate_measurements(self):
        limit = dict(metric="slack", scope="top", mode="normal", corner="slow",
                     domain="core", conditionsDigest="d1", unit="ns", value="1",
                     operator="<=", clock="clk", powerState="on")
        self.assertEqual(compare(limit, dict(limit))["status"], "pass")
        for key in ("clock", "mode", "corner", "powerState"):
            other = dict(limit, **{key: "other"})
            self.assertEqual(compare(limit, other)["status"], "incomparable", key)
        other = dict(limit)
        del other["clock"]
        self.assertEqual(compare(limit, other)["status"], "unknown")
