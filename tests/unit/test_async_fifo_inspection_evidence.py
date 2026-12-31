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
    def test_flag_checks_require_exact_domain_and_property_expression(self):
        from sael.verification.async_fifo_workbench import _flag_checks
        rtl = (ROOT / "examples/async_fifo/rtl/async_fifo.sv").read_text(encoding="utf8")
        sva = (ROOT / "examples/async_fifo/verif/async_fifo_sva.sv").read_text(encoding="utf8")
        self.assertTrue(all(_flag_checks(rtl, sva).values()))
        bad = sva.replace("empty == (rgray == rq2_wgray)", "empty == (rgray == rq1_wgray)")
        self.assertFalse(_flag_checks(rtl, bad)["empty_read_edge"])
        bad = sva.replace("a_full_flag: assert property (@(posedge wclk)",
                          "a_full_flag: assert property (@(posedge rclk)")
        self.assertFalse(_flag_checks(rtl, bad)["full_write_edge"])

    def test_sync_stages_require_their_destination_clock_and_reset(self):
        from sael.verification.async_fifo_workbench import _sync_structure
        rtl = (ROOT / "examples/async_fifo/rtl/async_fifo.sv").read_text(encoding="utf8")
        self.assertTrue(_sync_structure(rtl))
        for label, clock, reset in (("p_sync_r2w", "wclk", "w_ready"),
                                    ("p_sync_w2r", "rclk", "r_ready")):
            original = f"always_ff @(posedge {clock} or negedge {reset}) begin : {label}"
            self.assertIn(original, rtl)
            self.assertFalse(_sync_structure(rtl.replace(original,
                f"always_ff @(posedge wrong_clk or negedge {reset}) begin : {label}")))
            self.assertFalse(_sync_structure(rtl.replace(original,
                f"always_ff @(posedge {clock} or negedge wrong_reset) begin : {label}")))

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

    def test_cli_fifo_manifest_imports_current_run(self):
        from contextlib import redirect_stdout
        import io
        from sael.cli.main import main
        with tempfile.TemporaryDirectory() as tmp:
            project = shutil.copytree(ROOT / "examples/async_fifo", Path(tmp) / "fifo")
            raw = receipt_bytes(inspect_fifo(model_loader.load(project)))
            (project / "verif/inspection.log").write_bytes(raw)
            log = dict(schemaVersion=1, kind="Artifact", id="ART-INSPECTION", title="Inspection receipt",
                       revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                       path="verif/inspection.log", contentHash=hashlib.sha256(raw).hexdigest(), profiles=["default"])
            (project / ".sael/artifacts/ART-INSPECTION.json").write_text(json.dumps(log), encoding="utf8")
            manifest = Path(tmp) / "run.json"
            argv = ["--project", str(project), "--format", "json", "evidence", "fifo-manifest",
                    "--artifact", "ART-INSPECTION", "--run", "STRUCT-03",
                    "--started-at", "2026-01-01T00:00:00Z", "--ended-at", "2026-01-01T00:00:01Z",
                    "--output", str(manifest)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(argv), 0)
            run = json.loads(manifest.read_text(encoding="utf8"))
            status = {r["patternId"]: r["status"] for r in run["results"]}
            self.assertEqual(status["VP-AF-07"], "pass")
            self.assertEqual(status["VP-AF-01"], "inconclusive")
            evidence.import_manifest(model_loader.load(project), manifest, False)
            self.assertEqual(model_loader.load(project).runs["EV-STRUCT-03"], "current")

    def test_cli_fifo_manifest_refuses_receipt_not_matching_log(self):
        from contextlib import redirect_stdout
        import io
        from sael.cli.main import main
        with tempfile.TemporaryDirectory() as tmp:
            project = shutil.copytree(ROOT / "examples/async_fifo", Path(tmp) / "fifo")
            raw = receipt_bytes(dict(inspect_fifo(model_loader.load(project)), inputIdentity="stale"))
            (project / "verif/inspection.log").write_bytes(raw)
            log = dict(schemaVersion=1, kind="Artifact", id="ART-INSPECTION", title="Inspection receipt",
                       revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                       path="verif/inspection.log", contentHash=hashlib.sha256(raw).hexdigest(), profiles=["default"])
            (project / ".sael/artifacts/ART-INSPECTION.json").write_text(json.dumps(log), encoding="utf8")
            manifest = Path(tmp) / "run.json"
            argv = ["--project", str(project), "--format", "json", "evidence", "fifo-manifest",
                    "--artifact", "ART-INSPECTION", "--run", "STRUCT-04",
                    "--started-at", "2026-01-01T00:00:00Z", "--ended-at", "2026-01-01T00:00:01Z",
                    "--output", str(manifest)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(argv), 2)
            self.assertFalse(manifest.exists())

    def test_inspection_detects_first_stage_fanout(self):
        from sael.verification.async_fifo_workbench import _sync_structure
        rtl = (ROOT / "examples/async_fifo/rtl/async_fifo.sv").read_text(encoding="utf8")
        self.assertTrue(_sync_structure(rtl))
        self.assertFalse(_sync_structure(rtl + "\\nassign bad = rq1_wgray;"))

    def test_evidence_patterns_match_independent_requirement_mapping(self):
        from contextlib import redirect_stdout
        import io
        from sael.cli.main import main
        expected = {"REQ-AF-003": {"VP-AF-07", "VP-AF-08"}, "REQ-AF-004": {"VP-AF-01", "VP-AF-02"}}
        with tempfile.TemporaryDirectory() as tmp:
            project = shutil.copytree(ROOT / "examples/async_fifo", Path(tmp) / "fifo")
            raw = receipt_bytes(inspect_fifo(model_loader.load(project)))
            (project / "verif/inspection.log").write_bytes(raw)
            log = dict(schemaVersion=1, kind="Artifact", id="ART-INSPECTION", title="Inspection receipt",
                       revision=1, lifecycle="draft", owner="fixture", artifactKind="log",
                       path="verif/inspection.log", contentHash=hashlib.sha256(raw).hexdigest(), profiles=["default"])
            (project / ".sael/artifacts/ART-INSPECTION.json").write_text(json.dumps(log), encoding="utf8")
            manifest = Path(tmp) / "run.json"
            argv = ["--project", str(project), "--format", "json", "evidence", "fifo-manifest",
                    "--artifact", "ART-INSPECTION", "--run", "STRUCT-05",
                    "--started-at", "2026-01-01T00:00:00Z", "--ended-at", "2026-01-01T00:00:01Z",
                    "--output", str(manifest)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(argv), 0)
            run = json.loads(manifest.read_text(encoding="utf8"))
            reported = {r["patternId"] for r in run["results"]}
            allowed = set().union(*expected.values())
            self.assertTrue(reported <= allowed, reported)
            self.assertEqual(reported, {"VP-AF-07", "VP-AF-01", "VP-AF-02"})
            self.assertNotIn("VP-AF-08", reported)
            self.assertEqual({r["artifactId"] for r in run["results"]}, {"ART-INSPECTION"})
