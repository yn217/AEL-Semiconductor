import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evaluation_window as ew
import performance_view as pv
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_performance_contract_api import URL, make_view

SPEC = dict(pvt=dict(process="TT", voltage="0.8V", temperature="25C"), clock=dict(clockRef="clk0", frequency="1GHz"),
            load="burst-low", environment="soc",
            measurement=dict(warmup="10us", start="0", end="100us", includeIncomplete=False))
BUDGET = dict(id="B1", metricRef="M1", limit="16", comparison=">=", aggregation="mean", unit="GB/s",
              snapshot="S1", profile="P1")


def key_for(spec, profile="P1", environment=None):
    return ew.window_from_spec(dict(spec, environment=environment or spec["environment"]), "S1", profile)["key"]


def measurement(key, **changes):
    record = dict(id="X1", metricRef="M1", kind="measured", value="16", aggregation="mean", unit="GB/s",
                  sampleCount=5, snapshot="S1", profile="P1", source="run1", environment="soc", windowKey=key)
    record.update(changes)
    return record


class HttpContrast(unittest.TestCase):
    def fetch(self, measurements, spec, budgets=(BUDGET,)):
        root = Path(self.tmp.name)
        (root / "fixture.json").write_text(json.dumps(dict(
            fixtureId="T", profile="P1", snapshot="S1", provenance="test", budgets=list(budgets),
            measurements=measurements)), encoding="utf-8")
        real = pv.view_for
        params = dict(snapshot="S1", profile="P1")
        if spec is not None:
            params["evaluationWindow"] = json.dumps(spec)
        with mock.patch.object(pv, "view_for", side_effect=lambda _, *args: real(root, *args)):
            code, body = make_view().get(URL, params)
        self.assertEqual(code, 200)
        return body["data"]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def row(self, data):
        return data["budgets"][0]

    def test_bound_measurement_passes_through_api(self):
        data = self.fetch([measurement(key_for(SPEC))], SPEC)
        self.assertTrue(data["evaluationWindow"]["fixed"])
        row = self.row(data)
        self.assertEqual((row["status"], row["source"], row["environment"]), ("pass", "run1", "soc"))

    def test_each_single_change_is_not_applicable(self):
        base_key = key_for(SPEC)
        changes = {
            "pvt.process": dict(SPEC, pvt=dict(SPEC["pvt"], process="FF")),
            "pvt.voltage": dict(SPEC, pvt=dict(SPEC["pvt"], voltage="0.9V")),
            "pvt.temperature": dict(SPEC, pvt=dict(SPEC["pvt"], temperature="125C")),
            "clock.clockRef": dict(SPEC, clock=dict(SPEC["clock"], clockRef="clk1")),
            "clock.frequency": dict(SPEC, clock=dict(SPEC["clock"], frequency="2GHz")),
            "load": dict(SPEC, load="burst-high"),
            "environment": dict(SPEC, environment="emulation"),
            "measurement.warmup": dict(SPEC, measurement=dict(SPEC["measurement"], warmup="20us")),
            "measurement.start": dict(SPEC, measurement=dict(SPEC["measurement"], start="1us")),
            "measurement.end": dict(SPEC, measurement=dict(SPEC["measurement"], end="200us")),
            "measurement.includeIncomplete": dict(SPEC, measurement=dict(SPEC["measurement"], includeIncomplete=True)),
            "measurement.unit": dict(SPEC, measurement=dict(SPEC["measurement"], warmup="10000ns")),
        }
        for name, spec in changes.items():
            with self.subTest(change=name):
                self.tmp.cleanup()
                self.tmp = tempfile.TemporaryDirectory()
                row = self.row(self.fetch([measurement(base_key)], spec))
                self.assertEqual((row["status"], row["reason"]), ("unknown", "evaluation_window_not_applicable"))

    def test_profile_change_is_not_applicable(self):
        row = self.row(self.fetch([measurement(key_for(SPEC, profile="P2"))], SPEC))
        self.assertEqual((row["status"], row["reason"]), ("unknown", "evaluation_window_not_applicable"))

    def test_missing_measurement_window_is_not_applicable(self):
        spec = dict(SPEC)
        del spec["measurement"]
        data = self.fetch([measurement(key_for(SPEC))], spec)
        self.assertFalse(data["evaluationWindow"]["fixed"])
        self.assertEqual(self.row(data)["reason"], "evaluation_window_not_applicable")

    def test_invalid_time_unit_leaves_window_unfixed(self):
        spec = dict(SPEC, measurement=dict(SPEC["measurement"], warmup="10"))
        data = self.fetch([measurement(key_for(spec))], spec)
        self.assertFalse(data["evaluationWindow"]["fixed"])
        self.assertIn("measurement.warmup", data["evaluationWindow"]["missing"])
        self.assertEqual(self.row(data)["status"], "unknown")

    def test_synthesis_measurement_is_rejected_for_soc_window(self):
        synthesis = dict(SPEC, environment="synthesis")
        row = self.row(self.fetch([measurement(key_for(synthesis), environment="synthesis")], SPEC))
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["detail"], "synthesis result is not valid for a real SoC")

    def test_model_value_is_not_judged_through_api(self):
        row = self.row(self.fetch([measurement(key_for(SPEC), kind="model")], SPEC))
        self.assertEqual((row["status"], row["reason"]), ("unknown", "not_measured_value"))

    def test_unit_mismatch_is_explicit_through_api(self):
        row = self.row(self.fetch([measurement(key_for(SPEC), unit="MB/s")], SPEC))
        self.assertEqual((row["status"], row["reason"]), ("unknown", "unit_mismatch"))


if __name__ == "__main__":
    unittest.main()
