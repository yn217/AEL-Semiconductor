import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evaluation_window as ew
import performance_view as pv
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_performance_contract_api import FIXTURE, URL, make_view

SPEC = dict(pvt=dict(process="TT", voltage="0.8V", temperature="25C"), clock=dict(clockRef="clk0", frequency="1GHz"),
            load="burst-low", environment="soc",
            measurement=dict(warmup="10us", start="0", end="100us", includeIncomplete=False))
B = dict(id="B1", metricRef="M1", limit=16, comparison=">=", aggregation="mean", unit="GB/s")


def bound(**changes):
    spec = dict(SPEC, **changes)
    return ew.window_from_spec(spec, "S1", "P1")


def measured(window, **kw):
    r = ew.make_result(window, "measured", "M1", "16", "run1")
    return dict(r, id="X1", metricRef="M1", aggregation="mean", unit="GB/s", sampleCount=5, snapshot="S1", profile="P1",
                **kw)


class MeasurementWindow(unittest.TestCase):
    def test_complete_spec_is_fixed(self):
        w = bound()
        self.assertTrue(w["fixed"])
        self.assertEqual(w["missing"], [])

    def test_absent_measurement_fields_stay_unknown(self):
        w = ew.window_from_spec(dict(SPEC, measurement=dict(warmup="10us")), "S1", "P1")
        self.assertFalse(w["fixed"])
        self.assertEqual(w["missing"], ["measurement.start", "measurement.end", "measurement.includeIncomplete"])

    def test_include_incomplete_must_be_explicit_bool(self):
        w = bound(measurement=dict(warmup="10us", start="0", end="1", includeIncomplete="yes"))
        self.assertIn("measurement.includeIncomplete", w["missing"])
        self.assertFalse(w["fixed"])

    def test_no_spec_is_not_fixed(self):
        w = ew.window_from_spec(None, "S1", "P1")
        self.assertFalse(w["fixed"])
        self.assertIn("environment", w["missing"])
        self.assertIn("measurement.warmup", w["missing"])

    def test_measurement_change_changes_key(self):
        self.assertNotEqual(bound()["key"], bound(measurement=dict(SPEC["measurement"], warmup="20us"))["key"])

    def test_invalid_environment_is_rejected(self):
        with self.assertRaises(ValueError):
            ew.window_from_spec(dict(SPEC, environment="bench"), "S1", "P1")


class MeasuredVersusModel(unittest.TestCase):
    def test_model_value_is_never_judged_as_measured(self):
        m = dict(measured(bound()), kind="model")
        self.assertEqual(pv.budget_vs_measured([B], [m], "S1", "P1")[0]["reason"], "not_measured_value")

    def test_window_requires_measured_kind(self):
        w = bound()
        m = dict(measured(w), kind="model")
        row = pv.budget_vs_measured([B], [m], "S1", "P1", window=w)[0]
        self.assertEqual((row["status"], row["reason"]), ("unknown", "not_measured_value"))

    def test_bound_measured_value_passes_in_fixed_window(self):
        w = bound()
        row = pv.budget_vs_measured([B], [measured(w)], "S1", "P1", window=w)[0]
        self.assertEqual(row["status"], "pass")

    def test_unfixed_window_never_judges(self):
        w = ew.window_from_spec(dict(SPEC, measurement=dict(warmup="10us")), "S1", "P1")
        row = pv.budget_vs_measured([B], [measured(w)], "S1", "P1", window=w)[0]
        self.assertEqual((row["status"], row["reason"]), ("unknown", "evaluation_window_not_applicable"))

    def test_result_from_other_window_is_rejected(self):
        other = bound(load="burst-high")
        row = pv.budget_vs_measured([B], [measured(other)], "S1", "P1", window=bound())[0]
        self.assertEqual((row["status"], row["reason"]), ("unknown", "evaluation_window_not_applicable"))


class ApiEntry(unittest.TestCase):
    def test_missing_window_gives_unknown_budgets(self):
        code, body = make_view().get(URL, dict(snapshot="S1", profile="P1"))
        self.assertEqual(code, 200)
        self.assertTrue(all(r["status"] == "unknown" for r in body["data"]["budgets"]))

    def test_complete_window_is_applied(self):
        code, body = make_view().get(URL, dict(snapshot="S1", profile="P1", evaluationWindow=json.dumps(SPEC)))
        self.assertEqual(code, 200)
        self.assertEqual(body["data"]["evaluationWindow"]["fixed"], True)
        self.assertTrue(all(r["status"] == "unknown" for r in body["data"]["budgets"]))

    def test_invalid_window_is_rejected(self):
        view = make_view()
        self.assertEqual(view.get(URL, dict(snapshot="S1", profile="P1", evaluationWindow="{bad"))[0], 400)
        self.assertEqual(view.get(URL, dict(snapshot="S1", profile="P1",
                                            evaluationWindow=json.dumps(dict(SPEC, environment="bench"))))[0], 400)

    def test_fixture_view_with_window_does_not_pass_unbound_records(self):
        v = pv.view_for(FIXTURE, None, None, ew.window_from_spec(SPEC, "S1", "P1"))
        by = {r["budgetId"]: r for r in v["budgets"]}
        self.assertEqual(by["B-BW"]["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
