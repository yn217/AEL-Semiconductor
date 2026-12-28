import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.verification.formal_verification_view import project_view


class FormalProjectViewTest(unittest.TestCase):
    def test_report_is_pinned_and_formal_only(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "analysis/formal-report.json"
            self.assertEqual(project_view(root, "S", "P")["status"], "unknown")
            path.parent.mkdir()
            report = dict(kind="formal", snapshotId="S", profileId="P", results=[dict(
                taskRef="T", propertyRef="PROP", toolStatus="falsified", provenance="tool",
                counterexample=dict(steps=[dict(step=0, domain="clk", signals=[dict(symbol="x", value=1)])],
                                    initialState="reset", assumptionRefs=["A"], violatedProperty="PROP"))])
            path.write_text(json.dumps(report), encoding="utf-8")
            result = project_view(root, "S", "P")["report"]["results"][0]
            self.assertEqual(result["counterexample"]["origin"], "formal")
            self.assertEqual(result["counterexample"]["steps"][0]["domain"], "clk")
            self.assertEqual(project_view(root, "S0", "P")["status"], "rejected")
            report["kind"] = "simulation"
            path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(project_view(root, "S", "P")["status"], "rejected")
