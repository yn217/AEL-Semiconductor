"""Proposal validation must not copy or mutate the published graph."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from reviews import _validation_trial


class NoCopyMap(dict):
    def __iter__(self):
        raise AssertionError("published index was traversed")

    def copy(self):
        raise AssertionError("published index was copied")


class TrialTests(unittest.TestCase):
    def test_overlay_reads_published_and_isolates_writes(self):
        model = SimpleNamespace(records=NoCopyMap(A={"id": "A"}), resolved={"A"},
                                anchor_spans=NoCopyMap(A={"startLine": 1}), diagnostics=[])
        trial = _validation_trial(model)
        self.assertEqual(trial.records.get("A"), {"id": "A"})
        self.assertIn("A", trial.resolved)
        trial.records["B"] = {"id": "B"}
        trial.anchor_spans["B"] = {"startLine": 2}
        trial.resolved.add("B")
        self.assertIn("B", trial.resolved)
        self.assertNotIn("B", model.records)
        self.assertNotIn("B", model.anchor_spans)
        self.assertNotIn("B", model.resolved)


if __name__ == "__main__":
    unittest.main()
