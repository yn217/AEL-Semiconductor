import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import performance_comparability as pcmp
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit import test_performance_contract_model as m


def side(unit="GB/s", value="2", **over):
    s = dict(metric=copy.deepcopy(m.METRIC), workload=copy.deepcopy(m.WORKLOAD),
             window=copy.deepcopy(m.WINDOW), measurement=copy.deepcopy(m.MEAS))
    s["metric"]["unit"] = unit
    s["measurement"]["value"] = {"state": "known", "value": value}
    for k, v in over.items():
        rec, field = k.split("__")
        s[rec][field] = v
    return s


class ComparabilityTest(unittest.TestCase):
    def test_same_conditions_comparable(self):
        r = pcmp.compare(side(), side(value="4"))
        self.assertEqual((r["status"], r["ratio"]), ("comparable", "1/2"))

    def test_known_unit_conversion(self):
        r = pcmp.compare(side("GB/s", "1"), side("Gbit/s", "8"))
        self.assertEqual((r["status"], r["ratio"]), ("comparable", "1/1"))

    def test_unknown_unit_needs_basis(self):
        a, b = side("GB/s"), side("vendorBW")
        self.assertEqual(pcmp.compare(a, b)["status"], "not_comparable")
        r = pcmp.compare(a, b, {"unit": {"factor": "2", "basis": "vendor unit calibration"}})
        self.assertEqual(r["status"], "comparable")
        self.assertEqual(pcmp.compare(a, b, {"unit": {"factor": "2"}})["status"], "not_comparable")
        bad = {"unit": {"factor": "0", "basis": "x"}}
        self.assertEqual(pcmp.compare(a, b, bad)["status"], "not_comparable")
        self.assertEqual(pcmp.compare(a, b, {"unit": {"basis": "x"}})["status"], "not_comparable")
        self.assertEqual(pcmp.compare(b, b)["status"], "not_comparable")
        self.assertEqual(pcmp.compare(side("GB/s"), side("ns"), bad)["status"], "not_comparable")

    def test_binary_bandwidth_uses_exact_conversion(self):
        r = pcmp.compare(side("GiB/s", "1"), side("GB/s", "1"))
        self.assertEqual((r["status"], r["ratio"]), ("comparable", "2097152/1953125"))
        self.assertEqual(pcmp.compare(side("GiB/s"), side("GB/s", window__end="later"))["status"],
                         "not_comparable")

    def test_bandwidth_vs_latency_and_cycles(self):
        self.assertEqual(pcmp.compare(side("GB/s"), side("ns"))["status"], "not_comparable")
        a = side("cycles", metric__metricKind="latency")
        b = side("ns", metric__metricKind="latency")
        self.assertEqual(pcmp.compare(a, b)["status"], "not_comparable")

    def test_load_window_observation_differences(self):
        a = side()
        r = pcmp.compare(a, side(workload__concurrency={"state": "known", "value": "8"}))
        self.assertEqual(r["status"], "not_comparable")
        self.assertIn("concurrency", r["reasons"][0])
        self.assertEqual(pcmp.compare(a, side(window__end="c"))["status"], "not_comparable")
        self.assertEqual(pcmp.compare(a, side(metric__eventEnd="response"))["status"], "not_comparable")
        self.assertEqual(pcmp.compare(a, side(window__end="c"), {"window": "same steady state"})["status"], "comparable")
        self.assertEqual(pcmp.compare(a, side(window__end="c"), {"window": " "})["status"], "not_comparable")

    def test_unknown_value_unjudged_zero_known(self):
        b = side()
        b["measurement"]["value"] = {"state": "unknown"}
        self.assertEqual(pcmp.compare(side(), b)["status"], "unjudged")
        r = pcmp.compare(side(value="0"), side(value="0"))
        self.assertEqual((r["status"], r["ratio"]), ("comparable", None))

    def test_unknown_workload_or_missing_window_is_unjudged(self):
        a = side(workload__concurrency={"state": "unknown"})
        self.assertEqual(pcmp.compare(a, a)["status"], "unjudged")
        b = side()
        del b["window"]["end"]
        self.assertEqual(pcmp.compare(side(), b)["status"], "unjudged")


if __name__ == "__main__":
    unittest.main()

class InvalidMeasurementTest(unittest.TestCase):
    def test_missing_and_invalid_measurement_are_unjudged(self):
        for value in (None, {"state": "known"}, {"state": "known", "value": "NaN"}):
            b = side()
            b["measurement"]["value"] = value
            self.assertEqual(pcmp.compare(side(), b)["status"], "unjudged")
        b = side()
        del b["measurement"]
        self.assertEqual(pcmp.compare(side(), b)["status"], "unjudged")
