from decimal import Decimal
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import performance_contract as pc


def D(v):
    return Decimal(str(v))


class PerformanceContractTest(unittest.TestCase):
    def test_negative_components_cannot_be_hidden_by_aggregation(self):
        self.assertEqual(pc.add_cycles([(-2, "clk"), (5, "clk")], {"clk": 10})["status"], "unknown")
        self.assertEqual(pc.latency_summary([-1, 5])["status"], "unknown")

    def test_zero_or_missing_peak_cannot_be_a_ratio(self):
        measured = pc.bandwidth(8, 1)
        self.assertEqual(pc.compare_to_peak(measured, pc.bandwidth(0, 1))["status"], "unknown")
        self.assertEqual(pc.compare_to_peak(measured, dict(status="ok"))["status"], "unknown")

    def test_malformed_transaction_is_unknown(self):
        import performance_contract as pc
        window = dict(start=0, end=10, includeIncomplete=True)
        for tx in (dict(start=None, end=None, bits=8, accepted=True), dict(start=4, end=3, bits=8, accepted=True),
                   dict(start=0, end=2, bits=-1, accepted=True), dict(start=0, end=2, accepted=True)):
            self.assertEqual(pc.window_transactions([tx], window)['status'], 'unknown')

    def test_only_accepted_transactions_count(self):
        window = dict(start=0, end=10, includeIncomplete=True)
        r = pc.window_transactions([dict(start=0, end=2, bits=8, accepted=False),
                                    dict(start=0, end=2, bits=8, accepted=True)], window)
        self.assertEqual((r["status"], r["counted"], r["bitsPerSecond"]), ("ok", 1, "0.8"))
        self.assertEqual(pc.window_transactions([dict(start=0, end=2, bits=8)], window)["reasons"],
                         ["acceptance-unknown"])

    def test_window_straddling_transaction_unknown(self):
        window = dict(start=5, end=10, includeIncomplete=True)
        for tx in (dict(start=2, end=7, bits=8, accepted=True), dict(start=2, end=None, bits=8, accepted=True)):
            self.assertEqual(pc.window_transactions([tx], window)["reasons"], ["window-boundary-rule-undefined"])
        self.assertEqual(pc.window_transactions([dict(start=2, end=3, bits=8, accepted=True)], window)["counted"], 0)

    def test_peak_and_half_rate(self):  # PERF-D01/D02
        peak = pc.theoretical_peak(256, 10**9, 1)
        self.assertEqual(D(peak["gigabytesPerSecond"]), 32)
        self.assertEqual(peak["kind"], "theoretical")
        got = pc.bandwidth(128 * 10**9, 1)
        self.assertEqual(D(got["gigabytesPerSecond"]), 16)
        self.assertEqual(D(got["bytesPerSecond"]), 16 * 10**9)
        self.assertEqual(D(pc.compare_to_peak(got, peak)["ratio"]), D("0.5"))

    def test_peak_ddr_transfers(self):
        self.assertEqual(D(pc.theoretical_peak(64, 10**9, 2)["gigabytesPerSecond"]), 16)

    def test_invalid_inputs_unknown(self):
        for r in (pc.bandwidth(None, 1), pc.bandwidth(8, 0), pc.bandwidth(-1, 1), pc.bandwidth(True, 1),
                  pc.theoretical_peak(256, 0, 1), pc.theoretical_peak(256, "x", 1)):
            self.assertEqual(r["status"], "unknown")

    def test_latency_bases_fixed(self):
        ev = dict(request=1, accept=3, response=10)
        self.assertEqual(pc.latency(ev, "request-accept")["seconds"], "2")
        self.assertEqual(pc.latency(ev, "request-response")["seconds"], "9")
        self.assertEqual(pc.latency(ev, "accept-response")["seconds"], "7")
        self.assertEqual(pc.latency(ev, "start-end")["reasons"], ["unknown-basis"])
        self.assertEqual(pc.latency(dict(request=1), "accept-response")["reasons"], ["missing-event"])
        self.assertEqual(pc.latency(dict(request=5, accept=3), "request-accept")["reasons"], ["negative-latency"])

    def test_max_not_replaced_by_mean_and_percentile_method(self):  # PERF-D03
        self.assertEqual(pc.latency_summary([1, 2], [50])["reasons"], ["percentile-method-required"])
        s = pc.latency_summary([1, 2, 3, 4, 100], [50, 99], "nearest-rank")
        self.assertEqual(s["max"], "100")
        self.assertEqual(s["mean"], "22")
        self.assertEqual([p["value"] for p in s["percentiles"]], ["3", "100"])
        self.assertEqual(s["percentiles"][0]["method"], "nearest-rank")
        self.assertEqual(pc.percentile([1, 2, 3, 4], 50, "linear")["value"], "2.5")
        self.assertEqual(pc.percentile([1, 2], 50, None)["reasons"], ["percentile-method-required"])
        self.assertEqual(pc.percentile([1, 2], 101, "linear")["status"], "unknown")
        self.assertEqual(pc.percentile([], 50, "linear")["status"], "unknown")

    def test_window_policy(self):  # PERF-D04
        tx = [dict(start=0, end=2, bits=100, accepted=True), dict(start=3, end=None, bits=100, accepted=True)]
        w = dict(start=0, end=10, includeIncomplete=False)
        self.assertEqual(pc.window_transactions(tx + [dict(start=0, end=20, bits=100, accepted=True)], w)["reasons"],
                         ["window-boundary-rule-undefined"])
        r = pc.window_transactions(tx, w)
        self.assertEqual((r["counted"], r["incompleteCount"], r["bitsPerSecond"]), (1, 1, "10"))
        self.assertEqual(pc.window_transactions(tx, dict(w, includeIncomplete=True))["counted"], 2)
        self.assertEqual(pc.window_transactions(tx, dict(w, includeIncomplete="include"))["counted"], 2)
        self.assertEqual(pc.window_transactions(tx, dict(w, includeIncomplete="exclude"))["counted"], 1)
        self.assertEqual(pc.window_transactions(tx, dict(w, includeIncomplete="unspecified"))["reasons"],
                         ["incomplete-policy-required"])
        self.assertEqual(pc.window_transactions(tx, dict(start=0, end=10))["reasons"], ["incomplete-policy-required"])
        self.assertEqual(pc.window_transactions(tx, dict(includeIncomplete=True))["reasons"], ["measurement-window-undefined"])
        self.assertEqual(pc.window_transactions(tx, dict(start=5, end=5, includeIncomplete=True))["status"], "unknown")

    def test_cross_domain_cycles(self):  # PERF-D05
        clocks = {"a": 10**9, "b": 5 * 10**8}
        self.assertEqual(pc.add_cycles([(1, "a"), (1, "b")], clocks)["reasons"], ["cross-domain-cycle-sum"])
        self.assertEqual(D(pc.cycles_to_seconds(10, "b", clocks)["seconds"]), D("2e-8"))
        self.assertEqual(pc.cycles_to_seconds(10, "c", clocks)["reasons"], ["missing-clock"])
        self.assertEqual(pc.cycles_to_seconds(-1, "b", clocks)["reasons"], ["invalid-input"])
        self.assertEqual(D(pc.add_cycles([(2, "a"), (3, "a")], clocks)["seconds"]), D("5e-9"))

    def test_window_edge_warmup_and_clock_rules(self):
        window = dict(start=0, end=10, includeIncomplete=True)
        straddle_end = dict(start=1, end=20, bits=8, accepted=True)
        self.assertEqual(pc.window_transactions([straddle_end], window)["reasons"], ["window-boundary-rule-undefined"])
        self.assertEqual(pc.window_transactions([dict(start=11, end=20, bits=8, accepted=True)], window)["counted"], 0)
        warm = dict(window, warmup={"state": "known", "value": "5"})
        self.assertEqual(pc.window_transactions([], warm)["reasons"], ["warmup-rule-undefined"])
        self.assertEqual(pc.window_transactions([], dict(window, warmup={"state": "unknown"}))["status"], "unknown")
        self.assertEqual(pc.window_transactions([], dict(window, warmup={"state": "known", "value": "0"}))["status"], "ok")
        clocked = dict(window, clockRef="CLK_A")
        self.assertEqual(pc.window_transactions([dict(start=0, end=2, bits=8, accepted=True, clockRef="CLK_B")],
                                                clocked)["reasons"], ["clock-mismatch"])
        self.assertEqual(pc.window_transactions([dict(start=0, end=2, bits=8, accepted=True, clockRef="CLK_A")],
                                                clocked)["counted"], 1)


if __name__ == "__main__":
    unittest.main()
