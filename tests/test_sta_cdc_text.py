import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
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


if __name__ == "__main__":
    unittest.main()
