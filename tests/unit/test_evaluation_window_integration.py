from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import evaluation_window as ew
import performance_view
import power_contract

PVT = dict(process="tt", voltage="0.8", temperature="85")
CLK = dict(clockRef="CLK", frequency="1000")


MEASUREMENT = dict(warmup="10us", start="0", end="100us", includeIncomplete=False)


def win(env="soc", **kw):
    a = dict(snapshot_id="S1", profile_id="P1", pvt=PVT, clock=CLK, load="sat", environment=env)
    a.update(kw)
    return ew.bind_measurement(ew.make_window("W", **a), MEASUREMENT)


def perf_data(window, **meas):
    m = dict(id="M1", kind="measured", metricRef="bw", aggregation="mean", unit="MB/s", value="30", sampleCount=5,
             snapshot="S1", profile="P1", windowKey=window["key"], environment=window["environment"])
    m.update(meas)
    return dict(budgets=[dict(id="B1", metricRef="bw", limit="20", comparison=">=", aggregation="mean", unit="MB/s")],
                measurements=[m], evaluationWindow=window)


class PerformanceViewWindowTest(unittest.TestCase):
    def test_bound_measurement_is_judged(self):
        w = win()
        row = performance_view.build_view(perf_data(w), "S1", "P1")["budgets"][0]
        self.assertEqual(row["status"], "pass")

    def test_other_window_is_unknown(self):
        w = win()
        row = performance_view.build_view(perf_data(w, windowKey=win(load="low")["key"]), "S1", "P1")["budgets"][0]
        self.assertEqual((row["status"], row["reason"]), ("unknown", "evaluation_window_not_applicable"))

    def test_unbound_measurement_is_unknown(self):
        w = win()
        data = perf_data(w)
        del data["measurements"][0]["windowKey"]
        self.assertEqual(performance_view.build_view(data, "S1", "P1")["budgets"][0]["status"], "unknown")

    def test_synthesis_result_rejected_for_soc(self):
        syn = win("synthesis")
        data = perf_data(win(), windowKey=syn["key"], environment="synthesis")
        row = performance_view.build_view(data, "S1", "P1")["budgets"][0]
        self.assertEqual(row["status"], "unknown")
        self.assertIn("synthesis", row["detail"])

    def test_unfixed_target_window_is_unknown(self):
        w = win(load=None)
        view = performance_view.build_view(perf_data(w), "S1", "P1")
        self.assertEqual(view["budgets"][0]["status"], "unknown")
        self.assertEqual(view["evaluationWindow"]["missing"], ["load"])

    def test_no_window_keeps_previous_behavior(self):
        data = perf_data(win())
        del data["evaluationWindow"]
        view = performance_view.build_view(data, "S1", "P1")
        self.assertIsNone(view["evaluationWindow"])
        self.assertEqual(view["budgets"][0]["status"], "pass")


class PowerViewWindowTest(unittest.TestCase):
    def contract(self, **ev):
        e = dict(id="E1", kind="measured", snapshotId="S1", profileId="P1")
        e.update(ev)
        return dict(snapshotId="S1", profileId="P1", domains=[], steps=[], evidence=[e])

    def test_applicable_and_not_applicable(self):
        w = win()
        ok = power_contract.build_view(self.contract(windowKey=w["key"], environment="soc"), "S1", "P1", w)
        self.assertEqual(ok["evidence"][0]["windowStatus"], "applicable")
        bad = power_contract.build_view(self.contract(windowKey=win(load="low")["key"], environment="soc"), "S1", "P1", w)
        self.assertEqual(bad["evidence"][0]["windowStatus"], "not_applicable")
        self.assertTrue([d for d in bad["diagnostics"] if d["rule"] == "evaluation-window"])

    def test_synthesis_evidence_not_applicable_to_soc(self):
        syn = win("synthesis")
        view = power_contract.build_view(self.contract(windowKey=syn["key"], environment="synthesis"), "S1", "P1", win())
        self.assertIn("synthesis", view["evidence"][0]["windowReason"])

    def test_without_window_unchanged(self):
        view = power_contract.build_view(self.contract(), "S1", "P1")
        self.assertNotIn("windowStatus", view["evidence"][0])
        self.assertIsNone(view["evaluationWindow"])


if __name__ == "__main__":
    unittest.main()
