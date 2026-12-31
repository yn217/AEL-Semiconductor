import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import eda_report as eda
import evidence
import model_loader
import sta_cdc_text
from project_init import record

REPORT = """# tool: cdc-tool
# version: 2.1
# conditions: fixture
ERROR [CDC_UNSYNC] Unsynchronized crossing wr_ptr @ rtl/sync_fifo.sv:26
WARNING [CDC_RECONV] Reconvergence @ ../outside.sv:3
INFO [CDC_NOTE] No location
Path Group: clk   slack (VIOLATED) -0.2
# category: cdc
"""


def setup(tmp, text, version="2.1"):
    root = Path(tmp) / "project"
    shutil.copytree(ROOT / "examples/sync_fifo", root)
    path = root / "verif/cdc.rpt"
    path.write_text(text, "utf8")
    artifact = record("Artifact", "ART-CDC", artifactKind="log", path="verif/cdc.rpt",
        profiles=["default"], contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
    (root / ".sael/artifacts/ART-CDC.json").write_text(json.dumps(artifact), "utf8")
    model = model_loader.load(root)
    run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-CDC", title="CDC", revision=1,
        lifecycle="draft", owner="fixture", runId="cdc-1", profileId="default",
        tool=dict(name="cdc-tool", version=version), seed=None, startedAt="2026-01-01T00:00:00Z",
        endedAt="2026-01-01T00:01:00Z", provenance="imported", artifacts=["ART-CDC"], results=[],
        inputs=dict(evidence.input_digests(model), commandDigest="0"*64))
    template = Path(tmp) / "run.json"
    template.write_text(json.dumps(run), "utf8")
    return root, model, template


class StaCdcTextTests(unittest.TestCase):
    def test_import_and_unsupported(self):
        with TemporaryDirectory() as tmp:
            root, model, template = setup(tmp, REPORT)
            run, unsupported = sta_cdc_text.normalize(model, template, "ART-CDC", "cdc")
            first, second, third = run["edaDiagnostics"]
            self.assertEqual(unsupported, [7])
            self.assertEqual(first["location"]["line"], 26)
            self.assertEqual(first["id"], "TXT-L000004")
            self.assertEqual(second["unresolvedLocation"], "../outside.sv")
            self.assertEqual(third["locationCount"], 0)
            template.write_text(json.dumps(run), "utf8")
            evidence.import_manifest(model, template, False)
            self.assertEqual(eda.diagnostic_page(model_loader.load(root), "cdc")["total"], 3)

    def test_rejections(self):
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, REPORT, version="9")
            with self.assertRaises(ValueError):
                sta_cdc_text.normalize(model, template, "ART-CDC", "cdc")
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, REPORT)
            with self.assertRaises(ValueError):
                sta_cdc_text.normalize(model, template, "ART-CDC", "lint")
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, REPORT.replace("# version: 2.1", "# version: 2.1\n# version: 2.1"))
            with self.assertRaises(ValueError):
                sta_cdc_text.normalize(model, template, "ART-CDC", "cdc")

    def test_sta_category_imports_results_and_keeps_path_lines_unsupported(self):
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, REPORT.replace("# category: cdc", "# category: sta"))
            run, unsupported, summary = sta_cdc_text.normalize_with_summary(model, template, "ART-CDC", "sta")
            self.assertEqual({item["category"] for item in run["edaDiagnostics"]}, {"sta"})
            self.assertEqual(len(run["edaDiagnostics"]), 3)
            self.assertEqual(unsupported, [7])
            self.assertEqual(summary["category"], "sta")
            self.assertEqual(summary["unsupportedLines"], [7])

    def test_sta_category_rejects_tool_name_mismatch(self):
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, REPORT.replace("cdc-tool", "sta-tool"))
            with self.assertRaises(ValueError):
                sta_cdc_text.normalize(model, template, "ART-CDC", "sta")

    def test_category_cannot_relabel_report(self):
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, REPORT)
            with self.assertRaisesRegex(ValueError, "category"):
                sta_cdc_text.normalize(model, template, "ART-CDC", "sta")

    def test_profile_mismatch_rejected(self):
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, REPORT)
            manifest = json.loads(template.read_text("utf8"))
            manifest["profileId"] = "other"
            template.write_text(json.dumps(manifest), "utf8")
            with self.assertRaises(ValueError):
                sta_cdc_text.normalize(model, template, "ART-CDC", "cdc")

    def test_source_report_bytes_unchanged_after_import(self):
        with TemporaryDirectory() as tmp:
            root, model, template = setup(tmp, REPORT)
            report = root / "verif/cdc.rpt"
            before = hashlib.sha256(report.read_bytes()).hexdigest()
            sta_cdc_text.normalize(model, template, "ART-CDC", "cdc")
            self.assertEqual(hashlib.sha256(report.read_bytes()).hexdigest(), before)

    def test_summary_records_conditions_and_unsupported(self):
        with TemporaryDirectory() as tmp:
            _, model, template = setup(tmp, REPORT)
            run, _, summary = sta_cdc_text.normalize_with_summary(model, template, "ART-CDC", "cdc")
            self.assertEqual(summary["conditions"], "fixture")
            self.assertEqual(summary["tool"], dict(name="cdc-tool", version="2.1"))
            self.assertEqual(summary["unsupportedLines"], [7])
            self.assertEqual(summary["unsupportedLineCount"], 1)
            self.assertEqual(summary["unresolvedLocationCount"], 1)
            self.assertEqual(summary["notExecuted"], ["Tcl", "UPF"])
            self.assertEqual(summary["contentHash"], run["edaDiagnostics"][0]["contentHash"])
            self.assertEqual(summary["sourceLines"]["TXT-L000004"], 4)
            self.assertEqual(summary["vendorCompatibility"], "unverified")

    def test_missing_conditions_rejected(self):
        for text in (REPORT.replace("# conditions: fixture\n", ""), REPORT.replace("# conditions: fixture", "# conditions:  ")):
            with TemporaryDirectory() as tmp:
                _, model, template = setup(tmp, text)
                with self.assertRaises(ValueError):
                    sta_cdc_text.normalize(model, template, "ART-CDC", "cdc")

    def test_cli_writes_manifest_and_summary(self):
        with TemporaryDirectory() as tmp:
            root, _, template = setup(tmp, REPORT)
            out = Path(tmp) / "out.json"
            argv = ["x", "--project", str(root), "--template", str(template), "--artifact", "ART-CDC",
                    "--category", "cdc", "--output", str(out)]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()) as printed:
                sta_cdc_text.main()
            self.assertIn("unsupported lines skipped: 1", printed.getvalue())
            summary = json.loads(Path(str(out) + ".summary.json").read_text("utf8"))
            self.assertEqual(summary["unsupportedLines"], [7])
            self.assertNotIn("unsupportedLines", json.loads(out.read_text("utf8")))
            with mock.patch.object(sys, "argv", argv), self.assertRaises(FileExistsError):
                sta_cdc_text.main()
            other = Path(tmp) / "other.json"
            Path(str(other) + ".summary.json").write_text("existing", "utf8")
            argv[-1] = str(other)
            with mock.patch.object(sys, "argv", argv), self.assertRaises(FileExistsError):
                sta_cdc_text.main()
            self.assertFalse(other.exists())
            self.assertEqual(Path(str(other) + ".summary.json").read_text("utf8"), "existing")

    def test_cli_rejects_bad_category(self):
        with TemporaryDirectory() as tmp:
            root, _, template = setup(tmp, REPORT)
            argv = ["x", "--project", str(root), "--template", str(template), "--artifact", "ART-CDC",
                    "--category", "lint", "--output", str(Path(tmp) / "o.json")]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()),                     self.assertRaises(SystemExit):
                sta_cdc_text.main()


if __name__ == "__main__":
    unittest.main()
