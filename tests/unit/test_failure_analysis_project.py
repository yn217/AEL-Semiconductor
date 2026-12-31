import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from sael.analysis.failure_analysis import project_view, _comparison_refs

class ProjectFailureAnalysisTest(unittest.TestCase):
    def test_comparison_uses_only_resolved_current_typed_anchors(self):
        model = SimpleNamespace(profile='P', resolved={'A', 'B', 'C'}, stale={'C'}, sources={'S': 1, 'R': 1},
            records={'A': dict(kind='Anchor', artifact='S'), 'B': dict(kind='Anchor', artifact='R'),
                     'C': dict(kind='Anchor', artifact='R'), 'S': dict(artifactKind='spec', profiles=['P']),
                     'R': dict(artifactKind='rtl', profiles=['P'])})
        self.assertEqual(_comparison_refs(dict(spec='A', checker='B', rtl='C'), model),
                         dict(spec='A', checker='B'))
        self.assertEqual(_comparison_refs(dict(spec='B', rtl='missing'), model), {})

    def test_pinned_project_and_foreign_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(project_view(root, "S", "P")["status"], "unknown")
            path = root / "analysis" / "failure-analysis.json"
            path.parent.mkdir()
            session = dict(id="D", snapshotId="S", profileId="P", runId="R", selectedFailureRef="C",
                           investigationHistory=[])
            run = dict(session, freshness="current", provenance="tool")
            failure = dict(snapshotId="S", profileId="P", runId="R", checkpointRef="C", instanceRef="top.x",
                           expected=dict(state="known", value=1), actual=dict(state="known", value=0),
                           logAnchorRefs=[], waveRefs=[], classification="unknown")
            data = dict(kind="failure-analysis-candidate", session=session, run=run,
                        failures=[failure], mismatches=[], candidates=[])
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(project_view(root, "S", "P")["reportedFailures"][0]["actual"],
                             dict(state="known", value=0))
            self.assertEqual(project_view(root, "S", "Q")["status"], "rejected")
            data["failures"][0]["profileId"] = "Q"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(project_view(root, "S", "P")["status"], "rejected")
            data["failures"][0]["profileId"] = "P"
            data["failures"][0]["classification"] = "zzz"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(project_view(root, "S", "P")["status"], "rejected")
