"""Read-only EDA Workbench projection uses the existing evidence contract."""
import tests  # checkout bootstrap
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.integration.eda_workbench_view import workbench_page


class EdaWorkbenchTest(unittest.TestCase):
    def test_sta_text_measurement_is_informational_even_in_current_run(self):
        context = dict(scope="top", mode="normal", corner="ss", domain="clk", conditionsDigest="C")
        constraint = dict(metric="sta_setup_path_slack", profiles=["P"], unit="ns", value=1, operator=">=", **context)
        req = dict(id="REQ", kind="Requirement", edaConstraints=[constraint])
        measurement = dict(id="STA-TXT-L000012", requirementId="REQ", metric="sta_setup_path_slack",
                           method="measured", value=2, unit="ns", **context)
        run = dict(id="R", runId="RUN", profileId="P", tool=dict(name="STA", version="1"),
                   edaMeasurements=[measurement])
        model = SimpleNamespace(profile="P", records={"REQ": req},
                                by_kind={"Requirement": [req], "EvidenceRun": [run]}, runs={"R": "current"})
        with patch("sael.integration.eda_workbench_view.eda_report.page", return_value={}):
            view = workbench_page(model, "REQ")["adapterView"]
        self.assertEqual(view["acquiredMetrics"], [])
        self.assertEqual(view["evidence"][0]["comparisonStatus"], "informational")
        self.assertEqual(view["evidence"][0]["capability"], "unsupported")

    def test_run_summary_is_bounded_with_exact_omitted_count(self):
        runs = [dict(id=f"R{i}", runId=f"RUN{i}", profileId="P", tool={}, edaMeasurements=[])
                for i in range(125)]
        model = SimpleNamespace(profile="P", records={}, by_kind={"Requirement": [], "EvidenceRun": runs})
        view = workbench_page(model)["adapterView"]
        self.assertEqual(len(view["runs"]), 100)
        self.assertEqual(view["omittedRuns"], 25)

    def test_metrics_scope_and_tool_are_scoped_and_pass_does_not_approve(self):
        context = dict(scope="top", mode="normal", corner="ss", domain="clk", conditionsDigest="C")
        def constraint(metric, profiles):
            return dict(metric=metric, profiles=profiles, unit="ns", value=1, operator="<=", **context)
        req = dict(id="REQ", kind="Requirement", edaConstraints=[
            constraint("slack", ["P"]), constraint("crossings", ["P"]), constraint("other", ["Q"])])
        measured = dict(requirementId="REQ", metric="slack", method="measured", value=900, unit="ps", **context)
        runs = [
            dict(id="R1", runId="RUN1", profileId="P", tool=dict(name="STA", version="1", license="secret"),
                 edaMeasurements=[measured]),
            dict(id="R2", runId="RUN2", profileId="P", tool=dict(name="STA", version="0"),
                 edaMeasurements=[dict(measured, metric="crossings")]),
            dict(id="R3", runId="RUN3", profileId="Q", tool={}, edaMeasurements=[measured])]
        model = SimpleNamespace(profile="P", records={"REQ": req},
                                by_kind={"Requirement": [req], "EvidenceRun": runs},
                                runs={"R1": "current", "R2": "history"})
        with patch("sael.integration.eda_workbench_view.eda_report.page",
                   return_value=dict(items=[dict(status="pass")], nextOffset=None)):
            page = workbench_page(model, "REQ")
        view = page["adapterView"]
        self.assertEqual(view["acquiredMetrics"], ["slack"])
        self.assertEqual(view["missingMetrics"], ["crossings"])
        self.assertEqual(view["requirementStatus"], "unknown")
        self.assertEqual([r["runId"] for r in view["runs"]], ["RUN1", "RUN2"])
        self.assertNotIn("license", view["runs"][0]["tool"])
        self.assertTrue(view["readOnly"])
        self.assertEqual(view["evidence"][0]["normalizedValue"], "0.900")

    def test_same_metric_at_different_corner_is_not_acquired(self):
        context = dict(scope="top", mode="normal", corner="ss", domain="clk", conditionsDigest="C")
        c = dict(metric="slack", profiles=["P"], unit="ns", value=1, operator="<=", **context)
        req = dict(id="REQ", kind="Requirement", edaConstraints=[c, dict(c, corner="ff")])
        m = dict(requirementId="REQ", metric="slack", method="measured", value=2, unit="ns", **context)
        run = dict(id="R", runId="R1", profileId="P", tool={}, edaMeasurements=[m])
        model = SimpleNamespace(profile="P", records={"REQ": req},
                                by_kind={"Requirement": [req], "EvidenceRun": [run]}, runs={"R": "current"})
        with patch("sael.integration.eda_workbench_view.eda_report.page", return_value={}):
            view = workbench_page(model, "REQ")["adapterView"]
        self.assertEqual(view["missingMetrics"], ["slack"])
        self.assertEqual(view["acquiredMetrics"], [])
        self.assertEqual(view["requirementStatus"], "unknown")


if __name__ == "__main__":
    unittest.main()
