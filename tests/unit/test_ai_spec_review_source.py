from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.ai.ai_spec_review_workflow import source_context


class SourceContextTest(unittest.TestCase):
    def test_heading_table_and_paragraph_are_verified(self):
        lines = ["# FIFO", "", "| State | Action |", "| --- | --- |", "| Full | Read |", "", "Read and write."]
        source = SimpleNamespace(hash="source-hash", lines=len(lines),
                                 read=lambda first, size: lines[first - 1:first - 1 + size])
        model = SimpleNamespace(records={"S": {"kind": "Artifact", "artifactKind": "spec", "profiles": ["p"]}},
                                sources={"S": source}, stale=set(), profile="p", snapshot_id="s")
        units = list(source_context(model, ["S"]).values())
        self.assertTrue(all(u["text"] is not None for u in units))
        self.assertEqual(units[0]["text"], "FIFO")
        self.assertEqual(units[0]["startColumn"], 3)
        self.assertIn("Full", [u["text"] for u in units])
        self.assertEqual(units[-1]["text"], "Read and write.")


if __name__ == "__main__":
    unittest.main()
