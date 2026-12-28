import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from sael.analysis.failure_analysis import project_view

class ProjectFailureAnalysisTest(unittest.TestCase):
    def test_pinned_project_and_foreign_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(project_view(root, "S", "P")["status"], "unknown")
            path = root / "analysis" / "failure-analysis.json"
            path.parent.mkdir()
            session = dict(id="D", snapshotId="S", profileId="P", runId="R")
            run = dict(session, freshness="current", provenance="tool")
            data = dict(kind="failure-analysis-candidate", session=session, run=run,
                        failures=[dict(runId="R", checkpointRef="C", expected=1, actual=0)],
                        mismatches=[], candidates=[])
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(project_view(root, "S", "P")["reportedFailures"][0]["actual"], 0)
            self.assertEqual(project_view(root, "S", "Q")["status"], "rejected")
            data["failures"][0]["profileId"] = "Q"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(project_view(root, "S", "P")["status"], "rejected")
