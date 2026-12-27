import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evaluation_window as ew
import performance_view as pv
import power_contract as pc

SPEC = dict(pvt=dict(process="TT", voltage="0.8V", temperature="25C"), clock=dict(clockRef="clk0", frequency="1GHz"),
            load="burst-low", environment="soc",
            measurement=dict(warmup="10us", start="0", end="100us", includeIncomplete=False))
BUDGET = dict(id="B1", metricRef="M1", limit=16, comparison=">=", aggregation="mean", unit="GB/s")

CHANGES = {
    "pvt": dict(SPEC, pvt=dict(SPEC["pvt"], process="FF")),
    "clock": dict(SPEC, clock=dict(SPEC["clock"], frequency="2GHz")),
    "load": dict(SPEC, load="burst-high"),
    "window": dict(SPEC, measurement=dict(SPEC["measurement"], warmup="20us")),
}


def window(spec=SPEC, profile="P1"):
    return ew.window_from_spec(spec, "S1", profile)


def performance_fixture(root, bound_window):
    result = ew.make_result(bound_window, "measured", "M1", "16", "run1")
    measurement = dict(result, id="X1", metricRef="M1", aggregation="mean", unit="GB/s", sampleCount=5,
                       snapshot="S1", profile="P1")
    (Path(root) / "fixture.json").write_text(json.dumps(dict(
        fixtureId="F1", provenance="synthetic", snapshot="S1", profile="P1",
        budgets=[BUDGET], measurements=[measurement], samples=[], transactions=[], stalls=[])), encoding="utf8")


def performance_status(view_window, bound_window):
    with tempfile.TemporaryDirectory() as tmp:
        performance_fixture(tmp, bound_window)
        view = pv.view_for(tmp, None, None, view_window)
    row = view["budgets"][0]
    return row["status"], row.get("reason")


def power_contract(bound_window):
    result = ew.make_result(bound_window, "measured", "Q1", "1", "run1")
    return dict(snapshotId="S1", profileId="P1", domains=[], states=[], steps=[],
                evidence=[dict(result, id="E1", snapshotId="S1", profileId="P1")])


class PerformanceEntryContrast(unittest.TestCase):
    def test_control_window_passes(self):
        self.assertEqual(performance_status(window(), window()), ("pass", None))

    def test_each_single_change_is_unknown(self):
        base = window()
        for name, spec in CHANGES.items():
            with self.subTest(change=name):
                status, reason = performance_status(window(spec), base)
                self.assertEqual(status, "unknown")
                self.assertEqual(reason, "evaluation_window_not_applicable")

    def test_profile_change_is_unknown(self):
        status, reason = performance_status(window(profile="P2"), window())
        self.assertEqual((status, reason), ("unknown", "evaluation_window_not_applicable"))

    def test_missing_window_spec_is_unknown(self):
        self.assertEqual(performance_status(ew.window_from_spec(None, "S1", "P1"), window()),
                         ("unknown", "evaluation_window_not_applicable"))


class PowerEntryContrast(unittest.TestCase):
    def evidence_status(self, view_window, bound_window):
        view = pc.build_view(power_contract(bound_window), "S1", "P1", view_window)
        return view["evidence"][0]["windowStatus"], view["diagnostics"]

    def test_control_window_is_applicable(self):
        status, diagnostics = self.evidence_status(window(), window())
        self.assertEqual((status, diagnostics), ("applicable", []))

    def test_each_single_change_is_not_applicable(self):
        base = window()
        for name, spec in CHANGES.items():
            with self.subTest(change=name):
                status, diagnostics = self.evidence_status(window(spec), base)
                self.assertEqual(status, "not_applicable")
                self.assertEqual(diagnostics[0]["rule"], "evaluation-window")

    def test_profile_change_is_not_applicable(self):
        self.assertEqual(self.evidence_status(window(profile="P2"), window())[0], "not_applicable")

    def test_synthesis_result_is_not_applicable_to_soc(self):
        synthesis = dict(SPEC, environment="synthesis")
        status, _ = self.evidence_status(window(), window(synthesis))
        self.assertEqual(status, "not_applicable")


class ForgedEnvironment(unittest.TestCase):
    def test_synthesis_label_on_soc_key_is_rejected(self):
        target = window()
        forged = dict(ew.make_result(target, "measured", "M1", "16", "run1"), environment="synthesis")
        self.assertEqual(ew.applicability(forged, target), (False, "synthesis result is not valid for a real SoC"))

    def test_environment_mismatch_with_same_key_is_rejected(self):
        target = window()
        forged = dict(ew.make_result(target, "measured", "M1", "16", "run1"), environment="emulation")
        self.assertEqual(ew.applicability(forged, target), (False, "result environment differs from window"))


if __name__ == "__main__":
    unittest.main()
