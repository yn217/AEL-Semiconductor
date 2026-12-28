import sqlite3
import os
import shutil
from contextlib import closing
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import snapshot_projection
import model_loader


class ProjectionTest(unittest.TestCase):
    def test_cancellation_stops_projection_and_input_verification(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "fifo"
            shutil.copytree(Path(__file__).resolve().parents[2] / "examples/sync_fifo", root)
            model = model_loader.load(root)
            with self.assertRaisesRegex(snapshot_projection.snapshot_index.IndexBuildError, "canceled"):
                snapshot_projection.build(model, "index.sqlite3", cancel=lambda: True)
            self.assertFalse((root / "index.sqlite3").exists())
            with self.assertRaisesRegex(snapshot_projection.snapshot_index.IndexBuildError, "canceled"):
                snapshot_projection.verify_inputs(model, cancel=lambda: True)

    def test_record_and_search_projections_stream_on_demand(self):
        record = dict(kind="Requirement", title="R", statement="body")
        model = SimpleNamespace(root=Path.cwd(), fatal=False, records={"R": record}, paths={}, sources={},
            resolved=set(), ambiguous_anchors=set(), anchor_spans={}, valid_traces=set(), diagnostics=[],
            config=dict(projectId="P"), profiles={"P": {}}, profile="P", snapshot_id="S")
        with patch.object(snapshot_projection.model_loader, "digest", wraps=model_loader.digest) as digest:
            _, tables = snapshot_projection.project(model)
            self.assertFalse(any(call.args[0] is record for call in digest.call_args_list))
            self.assertEqual(next(tables["record"])["entity_id"], "R")
            self.assertTrue(any(call.args[0] is record for call in digest.call_args_list))
            self.assertEqual(next(tables["search_fts"])["body"], "body")

    def test_publish_verification_checks_bytes_and_new_sidecars(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "fifo"
            shutil.copytree(Path(__file__).resolve().parents[2] / "examples/sync_fifo", root)
            model = model_loader.load(root)
            snapshot_projection.verify_inputs(model)
            sidecar = next(p for p in model.manifest if p.name == "REQ-FIFO-002.json")
            source = next(iter(model.sources.values())).path
            for path in (sidecar, source):
                original, stamp = path.read_bytes(), path.stat()
                try:
                    path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                    with self.assertRaisesRegex(ValueError, "content changed"):
                        snapshot_projection.verify_inputs(model)
                finally:
                    path.write_bytes(original)
                    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            (root / ".sael/requirements/NEW.json").write_text("{}", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "input set changed"):
                snapshot_projection.verify_inputs(model)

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
