"""Read-only EDA Workbench projection uses the existing evidence contract."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.integration.eda_workbench_view import workbench_page


class EdaWorkbenchTest(unittest.TestCase):
    def test_metrics_scope_and_tool_are_scoped_and_pass_does_not_approve(self):
        req = dict(id="REQ", kind="Requirement", edaConstraints=[
            dict(metric="slack", profiles=["P"]), dict(metric="crossings", profiles=["P"]),
            dict(metric="other", profiles=["Q"])])
        measured = dict(requirementId="REQ", metric="slack", scope="top", method="measured")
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


if __name__ == "__main__":
    unittest.main()
