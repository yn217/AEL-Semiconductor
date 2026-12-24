"""Candidate workflow/scenario data stays complete and clearly unapproved."""
import json
import unittest
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "contracts" / "workflow-scenarios-candidate.json"


class WorkflowScenariosCandidate(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(DATA.read_text(encoding="utf-8"))

    def test_counts_and_ids(self):
        d = self.data
        self.assertEqual([w["id"] for w in d["workflows"]], [f"WF-{i:02d}" for i in range(1, 9)])
        self.assertEqual([s["id"] for s in d["scenarios"]], [f"SC-{i:02d}" for i in range(1, 21)])
        self.assertEqual(len(d["categories"]), 4)

    def test_every_workflow_in_exactly_one_category(self):
        used = [w for c in self.data["categories"] for w in c["workflows"]]
        self.assertEqual(sorted(used), sorted(w["id"] for w in self.data["workflows"]))

    def test_marked_candidate_without_invented_detail(self):
        self.assertEqual(self.data["status"], "candidate-not-approved")
        for s in self.data["scenarios"]:
            self.assertEqual(set(s), {"id", "title"})


if __name__ == "__main__":
    unittest.main()
