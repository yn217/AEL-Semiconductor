"""48-AT and PERF-D acceptance using independent provisional expectations."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import performance_contract as perf
import performance_view as view


class PerformanceAcceptance(unittest.TestCase):
    def test_48_at_01_and_perf_d01_d02(self):
        self.assertEqual(perf.theoretical_bandwidth_gbps(256, 10**9, 1), 32)
        # 128 accepted bits per cycle at 1 GHz, i.e. half of 256 bits.
        self.assertEqual(perf.measured_bandwidth_gbps(128 * 10**9, 10**9), 16)

    def test_48_at_02_at_03_and_perf_d03_d04(self):
        budget = dict(id="B", metricRef="M", limit=10, comparison="<=", aggregation="max", unit="ns",
                      latencyBasis="request-response")
        measured = dict(id="X", metricRef="M", value=5, aggregation="mean", unit="ns", sampleCount=2,
                        snapshot="S", profile="P", latencyBasis="request-response")
        row = view.budget_vs_measured([budget], [measured], "S", "P")[0]
        self.assertEqual((row["status"], row["reason"]), ("unknown", "aggregation_mismatch"))
        self.assertEqual(perf.window_transactions([], dict(start=0, end=10))["status"], "unknown")
        self.assertEqual(perf.window_transactions([], dict(start=0, end=10, includeIncomplete="exclude"))["status"], "ok")

    def test_48_at_05_and_perf_d05(self):
        self.assertEqual(perf.add_cycles([(1, "A"), (1, "B")], {"A": 10, "B": 10})["status"], "unknown")
        result = view.build_view(dict(snapshot="old", profile="P", samples=[1], transactions=[dict(id="T", requestNs=1)],
                                      stalls=[dict(resource="R")]), "S", "P")
        self.assertEqual(result["distribution"]["status"], "unknown")
        self.assertEqual((result["timeline"]["items"], result["stallCandidates"]), ([], []))

    def test_48_at_04_navigation_callbacks(self):
        subprocess.run(["node", str(ROOT / "tests/fixtures/performance_navigation_359.mjs")], check=True)


if __name__ == "__main__":
    unittest.main()
