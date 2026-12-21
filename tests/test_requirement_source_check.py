from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import requirement_source_check as check


class Source:
    def range_text(self, *args):
        return "REQ-1  Read\n is inhibited."


class RequirementSourceCheckTest(unittest.TestCase):
    def setUp(self):
        self.model = SimpleNamespace(snapshot_id="snap", records={
            "REQ-1": dict(kind="Requirement", statement="Read is inhibited.", sourceAnchors=["ANC-1"]),
            "ANC-1": dict(kind="Anchor", artifact="ART-1")},
            anchor_spans={"ANC-1": dict(startLine=1, startColumn=1, endLine=2, endColumn=15)},
            sources={"ART-1": Source()}, resolved={"ANC-1"})

    def test_literal_comparison_and_missing_source(self):
        self.assertEqual(check.compare(self.model, "REQ-1")["status"], "contained")
        self.model.records["REQ-1"]["statement"] = "Read is accepted."
        self.assertEqual(check.compare(self.model, "REQ-1")["status"], "different")
        self.model.resolved.clear()
        result = check.compare(self.model, "REQ-1")
        self.assertEqual(result["status"], "unknown")
        self.assertNotIn("text", result["sources"][0])
        with self.assertRaises(ValueError):
            check.compare(self.model, "missing")


if __name__ == "__main__":
    unittest.main()
