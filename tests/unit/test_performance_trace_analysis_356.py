"""#356 scoped bandwidth and latency measurements."""
from pathlib import Path
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core import performance_contract as perf
from sael.core.performance_trace_analysis import analyze_transactions, event_seconds

WINDOW = dict(profile="P1", snapshot="S1", start=0, end=1, timebase="T",
              boundary="[start,end)", includeIncomplete="exclude", warmupComplete=True)
CLOCKS = {"A": dict(frequencyHz=100, offsetSeconds=0, timebase="T"),
          "B": dict(frequencyHz=200, offsetSeconds="0.1", timebase="T")}


def seconds(n):
    return dict(seconds=n, timebase="T")


def tx(**kw):
    return dict(dict(id="X1", profile="P1", snapshot="S1", accepted=True, payloadBits=128_000_000_000,
                     request=seconds(0), accept=seconds("0.1"), response=seconds("0.3")), **kw)


def analyze(items, window=WINDOW, **kw):
    return analyze_transactions(items, window, CLOCKS, profile="P1", snapshot="S1",
                                basis=kw.pop("basis", "request-response"), **kw)


class PerformanceTraceTests(unittest.TestCase):
    def test_peak_and_accepted_payload_are_distinct(self):
        peak = perf.theoretical_peak(256, 1_000_000_000, 1)
        measured = analyze([tx(), tx(id="X2", accepted=False)])
        self.assertEqual(Decimal(peak["gigabytesPerSecond"]), 32)
        self.assertEqual(Decimal(measured["bandwidth"]["gigabytesPerSecond"]), 16)
        self.assertEqual(measured["excluded"], ["X2"])
        self.assertEqual(Decimal(perf.compare_to_peak(measured["bandwidth"], peak)["ratio"]), Decimal("0.5"))

    def test_basis_and_percentile_are_explicit(self):
        items = [tx(), tx(id="X2", request=seconds("0.1"), accept=seconds("0.2"), response=seconds("0.9"))]
        result = analyze(items, basis="request-accept", percentiles=[50], method="nearest-rank")
        self.assertEqual(Decimal(result["latency"]["mean"]), Decimal("0.1"))
        self.assertEqual(Decimal(result["latency"]["max"]), Decimal("0.1"))
        self.assertEqual(result["latency"]["percentiles"][0]["method"], "nearest-rank")
        result = analyze(items, percentiles=[50])
        self.assertEqual(result["latency"]["status"], "unknown")
        self.assertEqual(analyze(items, basis="average")["status"], "unknown")

    def test_cross_domain_requires_aligned_timebase_and_offset(self):
        item = tx(request=dict(cycles=10, clockRef="A"), accept=dict(cycles=20, clockRef="B"),
                  response=dict(cycles=60, clockRef="B"))
        result = analyze([item])
        self.assertEqual(Decimal(result["latency"]["max"]), Decimal("0.3"))
        clocks = {"A": dict(frequencyHz=100, timebase="T", offsetSeconds=0), "B": dict(frequencyHz=200)}
        self.assertEqual(event_seconds(item["accept"], clocks, "T")["status"], "unknown")
        self.assertEqual(perf.add_cycles([(10, "A"), (20, "B")], {"A": 100, "B": 200})["status"], "unknown")

    def test_window_boundary_incomplete_and_stale(self):
        self.assertEqual(analyze([tx(snapshot="S0")])["status"], "unknown")
        self.assertEqual(analyze([tx()], dict(WINDOW, profile="P0"))["status"], "unknown")
        self.assertEqual(analyze([tx()], dict(WINDOW, includeIncomplete=None))["status"], "unknown")
        pending = tx(id="X2", response=None, completed=False)
        self.assertEqual(analyze([pending])["excluded"], ["X2"])
        included = analyze([pending], dict(WINDOW, includeIncomplete="include"))
        self.assertEqual(included["latencyUnjudged"], ["X2"])
        self.assertFalse(included["latencyComplete"])
        self.assertEqual(analyze([tx(accept=seconds(1), response=seconds(2))])["excluded"], ["X1"])
        self.assertEqual(analyze([tx(response=None)])["status"], "unknown")
        self.assertEqual(analyze([tx(), tx()])["status"], "unknown")
