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

    def test_corner_and_domain_mismatch_stop_comparison(self):
        c = dict(metric="power", operator="<=", value=5, unit="mW", scope="fifo", mode="idle",
                 corner="ss", domain="clk", conditionsDigest="0"*64)
        m = dict(c, value=4)
        self.assertEqual(eda.compare(c, m)["status"], "pass")
        self.assertEqual(eda.compare(c, dict(m, corner="ff")), dict(status="incomparable", reasons=["corner"]))
        self.assertEqual(eda.compare(c, dict(m, domain="clk2")), dict(status="incomparable", reasons=["domain"]))
        both = eda.compare(c, dict(m, corner="ff", domain="clk2", mode="active"))
        self.assertEqual(both["status"], "incomparable")
        self.assertEqual(both["reasons"], ["mode", "corner", "domain"])

    def test_multiple_corners_judged_individually_and_missing_corner_not_pass(self):
        def constraint(corner):
            return dict(id="LIMIT-" + corner, metric="power", operator="<=", value=5, unit="mW", scope="fifo",
                        mode="idle", corner=corner, domain="clk", conditionsDigest="0"*64, profiles=["default"])

        def measurement(corner, value):
            return dict(requirementId="REQ-1", metric="power", value=value, unit="mW", scope="fifo", mode="idle",
                        corner=corner, domain="clk", conditionsDigest="0"*64, method="measured")

        run = dict(id="EV-1", runId="r1", tool=dict(name="fixture", version="1"))
        req = dict(id="REQ-1", kind="Requirement",
                   edaConstraints=[constraint("ss"), constraint("ff"), constraint("tt")])

        class Model:
            profile = "default"
            records = {"REQ-1": req}
            by_kind = {"Requirement": [req]}
            runs = {"EV-1": "current"}
            eda_measurement_index = {("REQ-1", "power"): [(run, measurement("ss", 4)), (run, measurement("ff", 6))]}

        pairs = {(r["constraint"]["corner"], r["measurement"]["corner"]): r["status"] for r in eda.rows(Model)}
        self.assertEqual(pairs[("ss", "ss")], "pass")
        self.assertEqual(pairs[("ff", "ff")], "fail")
        self.assertEqual(pairs[("ss", "ff")], "incomparable")
        self.assertEqual(pairs[("ff", "ss")], "incomparable")
        self.assertEqual({s for (c, m), s in pairs.items() if c == "tt"}, {"incomparable"})

    def test_per_corner_constraints_with_matching_measurements(self):
        def constraint(corner):
            return dict(id="LIMIT-" + corner, metric="power", operator="<=", value=5, unit="mW", scope="fifo",
                        mode="idle", corner=corner, domain="clk", conditionsDigest="0"*64, profiles=["default"])

        def measurement(corner, value):
            return dict(requirementId="REQ-1", metric="power", value=value, unit="mW", scope="fifo", mode="idle",
                        corner=corner, domain="clk", conditionsDigest="0"*64, method="measured")

        # Each constraint is compared with every measurement of the metric; only same-corner pairs are comparable.
        ss, ff = constraint("ss"), constraint("ff")
        self.assertEqual(eda.compare(ss, measurement("ss", 4))["status"], "pass")
        self.assertEqual(eda.compare(ff, measurement("ff", 6))["status"], "fail")
        self.assertEqual(eda.compare(ff, measurement("ss", 4))["status"], "incomparable")

        run = dict(id="EV-1", runId="r1", tool=dict(name="fixture", version="1"))
        req = dict(id="REQ-1", kind="Requirement", edaConstraints=[ss, ff, constraint("tt")])

        class Model:
            profile = "default"
            records = {"REQ-1": req}
            by_kind = {"Requirement": [req]}
            runs = {"EV-1": "current"}
            eda_measurement_index = {("REQ-1", "power"): [(run, measurement("ss", 4))]}

        out = list(eda.rows(Model))
        by_pair = {(r["constraint"]["corner"], r["measurement"]["corner"]): r["status"] for r in out}
        self.assertEqual(by_pair[("ss", "ss")], "pass")
        self.assertEqual(by_pair[("ff", "ss")], "incomparable")
        self.assertEqual(by_pair[("tt", "ss")], "incomparable")
        self.assertNotIn("pass", [s for (c, mc), s in by_pair.items() if c != mc])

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
