import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import evidence
from sael.verification.async_fifo_workbench import inspect_fifo, receipt_bytes, evidence_manifest


class AsyncFifoInspectionEvidenceTests(unittest.TestCase):
    def test_receipt_import_and_stale_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = shutil.copytree(ROOT / "examples/async_fifo", Path(tmp) / "fifo")
            model = model_loader.load(project)
            receipt = inspect_fifo(model)
            self.assertEqual([r["status"] for r in receipt["rows"]], ["pass", "pass"])
            raw = receipt_bytes(receipt)
            (project / "verif/inspection.log").write_bytes(raw)
            log = dict(schemaVersion=1, kind="Artifact", id="ART-INSPECTION", title="Inspection receipt",
                       revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                       path="verif/inspection.log", contentHash=hashlib.sha256(raw).hexdigest(), profiles=["default"])
            (project / ".sael/artifacts/ART-INSPECTION.json").write_text(json.dumps(log), encoding="utf8")
            model = model_loader.load(project)
            run = evidence_manifest(model, receipt, "ART-INSPECTION", "STRUCT-01",
                                    "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z")
            manifest = Path(tmp) / "run.json"
            manifest.write_text(json.dumps(run), encoding="utf8")
            evidence.import_manifest(model, manifest, False)
            loaded = model_loader.load(project)
            self.assertEqual(loaded.runs["EV-STRUCT-01"], "current")
            self.assertNotEqual(loaded.execution.get("REQ-AF-003"), "pass")  # physical check remains missing
            self.assertNotEqual(loaded.execution.get("REQ-AF-004"), "pass")  # FX-02 behavior is not executed
            changed = dict(receipt, inputIdentity="bad")
            with self.assertRaises(ValueError):
                evidence_manifest(loaded, changed, "ART-INSPECTION", "STRUCT-02",
                                  run["startedAt"], run["endedAt"])

    def test_fx02_full_from_read_pointer_domain_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = shutil.copytree(ROOT / "examples/async_fifo", Path(tmp) / "fifo")
            rtl = project / "rtl/async_fifo.sv"
            text = rtl.read_text(encoding="utf8")
            wrong = text.replace("assign full = (wgray == {~wq2_rgray", "assign full = (wgray == {~rq2_wgray")
            self.assertNotEqual(wrong, text)
            rtl.write_text(wrong, encoding="utf8", newline="\n")
            with self.assertRaises(ValueError):
                inspect_fifo(model_loader.load(project))

    def test_inspection_detects_first_stage_fanout(self):
        from sael.verification.async_fifo_workbench import _sync_structure
        rtl = (ROOT / "examples/async_fifo/rtl/async_fifo.sv").read_text(encoding="utf8")
        self.assertTrue(_sync_structure(rtl))
        self.assertFalse(_sync_structure(rtl + "\\nassign bad = rq1_wgray;"))
