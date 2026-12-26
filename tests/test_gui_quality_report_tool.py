import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("gui_quality_report_tool",
    Path(__file__).resolve().parents[1] / "tools" / "gui_quality_report.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class QualityReportTest(unittest.TestCase):
    def test_empty_evidence_cannot_pass(self):
        self.assertEqual(tool.report({})["status"], "BLOCKED")
