import sqlite3
from contextlib import closing
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import snapshot_projection


class ProjectionTest(unittest.TestCase):
    def test_rebuild_projects_evidence_and_preserves_nonindex_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            records = {
                "REQ": dict(kind="Requirement", title="Requirement"),
                "OB": dict(kind="VerificationObligation", requirementId="REQ", acceptanceId="AC",
                           viewpoint="FUNC", applicability="applicable"),
                "VP": dict(kind="VerificationPattern", expected=[
                    dict(id="CP", stimulusRef="ST", expected="value", obligationRefs=["OB"])]),
                "RUN": dict(kind="EvidenceRun", profileId="P", provenance="real", results=[
                    dict(patternId="VP", checkpointId="CP", status="pass", reason="observed")])
            }
            model = SimpleNamespace(root=root, fatal=False, records=records, paths={}, sources={}, resolved=set(),
                ambiguous_anchors=set(), anchor_spans={}, valid_traces=set(), inputs={}, runs={"RUN": "current"},
                diagnostics=[dict(ruleId="R1", severity="warning", blocking=False)],
                config=dict(projectId="P1"), profiles={"P": {}}, profile="P", snapshot_id="S1")
            snapshot_projection.build(model, "index.sqlite3")
            model.snapshot_id = "S2"
            snapshot_projection.build(model, "index.sqlite3")
            with closing(sqlite3.connect(root / "index.sqlite3")) as db:
                self.assertEqual(db.execute("SELECT snapshot_id FROM snapshot").fetchone()[0], "S2")
                self.assertEqual(db.execute("SELECT freshness FROM evidence_result").fetchone()[0], "current")
                self.assertEqual(db.execute("SELECT count(*) FROM checkpoint_obligation").fetchone()[0], 1)
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            other = root / "source.txt"
            other.write_text("original")
            with self.assertRaises(ValueError):
                snapshot_projection.build(model, "source.txt")
            self.assertEqual(other.read_text(), "original")
