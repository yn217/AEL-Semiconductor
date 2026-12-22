import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import eda_capability
import eda_report as eda
import evidence
import model_loader
import sarif_adapter
from project_init import record


class EdaTests(unittest.TestCase):
    def test_sarif_diagnostics_and_location(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", root)
            report = {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "lint-tool", "version": "1"}},
                "results": [
                    {"ruleId": "L001", "level": "warning", "kind": "fail", "message": {"text": "Check reset"},
                     "locations": [{"physicalLocation": {"artifactLocation": {"uri": "rtl/sync_fifo.sv"},
                                                        "region": {"startLine": 26}}}]},
                    {"ruleId": "L002", "message": {"text": "Unmapped"},
                     "locations": [{"physicalLocation": {"artifactLocation": {"uri": "../outside.sv"},
                                                        "region": {"startLine": 1}}}]}]}]}
            path = root / "verif/lint.sarif"
            path.write_text(json.dumps(report), "utf8")
            artifact = record("Artifact", "ART-SARIF", artifactKind="log", path="verif/lint.sarif",
                profiles=["default"], contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
            (root / ".sael/artifacts/ART-SARIF.json").write_text(json.dumps(artifact), "utf8")
            model = model_loader.load(root)
            run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-LINT", title="Lint", revision=1,
                lifecycle="draft", owner="fixture", runId="lint-1", profileId="default",
                tool=dict(name="lint-tool", version="1"), seed=None, startedAt="2026-01-01T00:00:00Z",
                endedAt="2026-01-01T00:01:00Z", provenance="imported", artifacts=["ART-SARIF"], results=[],
                inputs=dict(evidence.input_digests(model), commandDigest="0"*64))
            template = Path(tmp) / "run.json"
            template.write_text(json.dumps(run), "utf8")
            normalized = sarif_adapter.normalize(model, template, "ART-SARIF", "lint")
            first, second = normalized["edaDiagnostics"]
            self.assertEqual(first["location"]["line"], 26)
            self.assertNotIn("location", second)
            self.assertEqual(second["unresolvedLocation"], "../outside.sv")
            template.write_text(json.dumps(normalized), "utf8")
            evidence.import_manifest(model, template, False)
            updated = model_loader.load(root)
            self.assertEqual(eda.diagnostic_page(updated, "lint")["total"], 2)

    def test_capability_classification(self):
        ok = eda_capability.classify("lint-tool", "1", "sarif", "2.1.0")
        self.assertEqual(ok["status"], "experimental")
        self.assertEqual(eda_capability.classify("lint-tool", "1", "sarif", "2.0.0")["code"], "EDA-152-E02")
        self.assertEqual(eda_capability.classify("lint-tool", "", "sarif", "2.1.0")["code"], "EDA-152-E01")
        self.assertEqual(eda_capability.classify("x", "unknown", "ael-eda-csv", "1")["status"], "unsupported")
        self.assertEqual(eda_capability.classify("x", "1", "vcd", "1")["status"], "unsupported")

    def test_units_and_context(self):
        c = dict(metric="power", operator="<=", value=5, unit="mW", scope="fifo", mode="idle",
                 corner="ss", domain="clk", conditionsDigest="0"*64)
        m = dict(c, value=.004, unit="W")
        self.assertEqual(eda.compare(c, m)["margin"], "1")
        self.assertEqual(eda.compare(c, dict(m, mode="active"))["status"], "incomparable")
        self.assertEqual(eda.compare(c, dict(m, unit="cycles"))["status"], "incomparable")
        self.assertEqual(eda.compare(c, dict(m, value=.006))["status"], "fail")

    def test_stage_and_power_state_context(self):
        c = dict(metric="power", operator="<=", value=5, unit="mW", scope="fifo", mode="idle",
                 corner="ss", domain="clk", conditionsDigest="0"*64, stage="post_route", powerState="on")
        m = dict(c, value=4)
        self.assertEqual(eda.compare(c, m)["status"], "pass")
        self.assertEqual(eda.compare(c, dict(m, stage="pre_cts"))["reasons"], ["stage"])
        self.assertEqual(eda.compare(c, dict(m, powerState="retention"))["status"], "incomparable")
        missing = {k: v for k, v in m.items() if k != "powerState"}
        self.assertEqual(eda.compare(c, missing), dict(status="unknown", reasons=["powerState"]))
        legacy = {k: v for k, v in c.items() if k not in ("stage", "powerState")}
        self.assertEqual(eda.compare(legacy, dict(m, stage="pre_cts"))["status"], "pass")

    def test_csv_to_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", root)
            reqpath = root / ".sael/requirements/REQ-FIFO-003-A.json"
            req = json.loads(reqpath.read_text("utf8"))
            constraint = dict(id="LIMIT-01", metric="power", operator="<=", value=5, unit="mW",
                scope="fifo", mode="idle", corner="ss", domain="clk", conditionsDigest="0"*64, profiles=["default"])
            reqpath.write_text(json.dumps(dict(req, edaConstraints=[constraint])), "utf8")
            path = root / "verif/power.csv"
            with path.open("w", encoding="utf8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=eda.CSV_FIELDS)
                writer.writeheader()
                writer.writerow(dict(id="MEAS-01", requirementId=req["id"], metric="power", value="0.004",
                    unit="W", scope="fifo", mode="idle", corner="ss", domain="clk",
                    conditionsDigest="0"*64, method="measured"))
            artifact = record("Artifact", "ART-POWER", artifactKind="log", path="verif/power.csv",
                profiles=["default"], contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
            (root / ".sael/artifacts/ART-POWER.json").write_text(json.dumps(artifact), "utf8")
            model = model_loader.load(root)
            run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-POWER", title="Power", revision=1,
                lifecycle="draft", owner="fixture", runId="power-1", profileId="default",
                tool=dict(name="fixture", version="1"), seed=None, startedAt="2026-01-01T00:00:00Z",
                endedAt="2026-01-01T00:01:00Z", provenance="imported", artifacts=["ART-POWER"], results=[],
                inputs=dict(evidence.input_digests(model), commandDigest="0"*64))
            template = Path(tmp) / "template.json"
            template.write_text(json.dumps(run), "utf8")
            normalized = eda.normalize(model, template, "ART-POWER")
            self.assertEqual(normalized["edaMeasurements"][0]["sourceLine"], 2)
            template.write_text(json.dumps(normalized), "utf8")
            evidence.import_manifest(model, template, False)
            updated = model_loader.load(root)
            row = eda.page(updated, req["id"])["items"][0]
            self.assertEqual(row["status"], "pass")
            self.assertEqual(row["margin"], "1")


if __name__ == "__main__":
    unittest.main()
