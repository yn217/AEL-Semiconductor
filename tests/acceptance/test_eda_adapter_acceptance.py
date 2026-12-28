"""Issue #537 / docs/93 section 6 and 8.6. Run: python tests/test_eda_adapter_acceptance.py

Expected values are written from docs/93 and tests/contracts/system-integration-oracles.json,
not copied from product output. Items needing the unimplemented adapter (eda_adapter module,
import states, capability declaration) fail explicitly; nothing is skipped or xfailed.
"""
import csv
from decimal import Decimal
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import eda_report as eda
import evidence
import model_loader
from project_init import record
import eda_execution_record

ORACLES = json.loads((ROOT / "tests/contracts/system-integration-oracles.json").read_text("utf8"))
ORACLE = {c["id"]: c for c in ORACLES["cases"]}
CTX = dict(scope="fifo", mode="idle", corner="ss", domain="clk", conditionsDigest="0" * 64)


def adapter(case):
    try:
        return importlib.import_module("eda_adapter")
    except ImportError:
        raise AssertionError(case + ": EDA adapter (docs/93 8.1 AdapterCapability/ImportManifest) is not implemented") from None


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = shutil.copytree(ROOT / "examples/sync_fifo", self.tmp / "project")
        self.req = "REQ-FIFO-003-A"
        reqpath = self.root / ".sael/requirements" / (self.req + ".json")
        constraint = dict(id="LIMIT-01", metric="timing", operator="<=", value=1, unit="ns",
                          profiles=["default"], **CTX)
        reqpath.write_text(json.dumps(dict(json.loads(reqpath.read_text("utf8")), edaConstraints=[constraint])), "utf8")

    def csv_artifact(self, rows, truncate=0):
        path = self.root / "verif/timing.csv"
        with path.open("w", encoding="utf8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=eda.CSV_FIELDS)
            writer.writeheader()
            for row in rows:
                writer.writerow(dict(id="M-1", requirementId=self.req, method="measured", **CTX, **row))
        if truncate:
            path.write_bytes(path.read_bytes()[:-truncate])
        art = record("Artifact", "ART-T", artifactKind="log", path="verif/timing.csv",
                     profiles=["default"], contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
        (self.root / ".sael/artifacts/ART-T.json").write_text(json.dumps(art), "utf8")
        return model_loader.load(self.root)

    def template(self, model, run_id="t-1", **extra):
        run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-T", title="Timing", revision=1,
                   lifecycle="draft", owner="fixture", runId=run_id, profileId="default",
                   tool=dict(name="fixture", version="1"), seed=None, startedAt="2026-01-01T00:00:00Z",
                   endedAt="2026-01-01T00:01:00Z", provenance="imported", artifacts=["ART-T"], results=[],
                   inputs=dict(evidence.input_digests(model), commandDigest="0" * 64), **extra)
        path = self.tmp / "template.json"
        path.write_text(json.dumps(run), "utf8")
        return path

    def imported(self, model, run_id="t-1"):
        tpl = self.template(model, run_id)
        run = eda.normalize(model, tpl, "ART-T")
        tpl.write_text(json.dumps(run), "utf8")
        evidence.import_manifest(model, tpl, False)
        return model_loader.load(self.root), tpl

    def evidence_files(self):
        return sorted(p.name for p in (self.root / ".sael/evidence").glob("*.json"))


class EdaDetail(Base):
    CAP = dict(adapterId="a", adapterVersion="1", toolName="sta", supportedToolVersions=["2.0"],
               formatVersions=["1"], artifactKinds=["log"], metrics=["timing"], readOnly=True, limitations=[])

    def test_d01_supported_version_is_not_unsupported(self):
        mod = adapter("EDA-D01")
        self.assertEqual(mod.classify(self.CAP, toolVersion="2.0", formatVersion="1")["status"], "supported")

    def test_d01_unsupported_version_is_unsupported(self):
        mod = adapter("EDA-D01")
        self.assertEqual(mod.classify(self.CAP, toolVersion="9.9", formatVersion="1")["status"], "unsupported")

    def test_d02_complete_csv_is_accepted(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        run = eda.normalize(model, self.template(model), "ART-T")
        self.assertEqual(len(run["edaMeasurements"]), 1)

    def test_d02_truncated_csv_is_not_accepted_as_complete(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")], truncate=4)
        with self.assertRaises(ValueError):
            eda.normalize(model, self.template(model), "ART-T")

    def test_d02_truncated_report_reports_complete_false(self):
        mod = adapter("EDA-D02")
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")], truncate=4)
        result = mod.import_report_artifact(model, self.template(model), "ART-T")
        self.assertIs(result["complete"], False)
        self.assertEqual((result["state"], result["records"]), ("failed", []))
        self.assertEqual(self.evidence_files(), [])

    def test_d02_complete_report_reports_complete_true(self):
        mod = adapter("EDA-D02")
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        result = mod.import_report_artifact(model, self.template(model), "ART-T")
        self.assertIs(result["complete"], True)
        self.assertEqual(len(result["records"]), 1)

    def test_d02_unknown_artifact_reports_complete_false(self):
        mod = adapter("EDA-D02")
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        self.assertIs(mod.import_report_artifact(model, self.template(model), "ART-NONE")["complete"], False)

    def test_d03_ps_ns_conversion(self):
        c = dict(metric="timing", operator="<=", value=1, unit="ns", **CTX)
        m = dict(c, value=900, unit="ps")
        r = eda.compare(c, m)
        self.assertEqual(r["status"], "pass")
        self.assertEqual((Decimal(r["value"]), Decimal(r["margin"])), (Decimal("0.9"), Decimal("0.1")))
        self.assertEqual(eda.compare(c, dict(m, value=1100))["status"], "fail")

    def test_d03_original_unit_is_retained(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        item = eda.normalize(model, self.template(model), "ART-T")["edaMeasurements"][0]
        self.assertEqual((item["unit"], item["value"]), ("ps", 900.0))

    def test_d03_cross_dimension_is_incomparable(self):
        c = dict(metric="timing", operator="<=", value=1, unit="ns", **CTX)
        self.assertEqual(eda.compare(c, dict(c, value=1, unit="mW"))["status"], "incomparable")

    def test_d04_same_digest_reimport_is_idempotent(self):
        self.assertEqual(ORACLE["EDA-D04"]["expected"]["operation"], "idempotent")
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        updated, tpl = self.imported(model)
        before = self.evidence_files()
        again = evidence.import_manifest(updated, tpl, False)
        self.assertTrue(again["existing"])
        self.assertFalse(again["written"])
        self.assertEqual(self.evidence_files(), before)
        self.assertEqual(len(before), 1)

    def test_d05_same_run_different_digest_conflicts(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        updated, tpl = self.imported(model)
        before = [(p.name, p.read_bytes()) for p in (self.root / ".sael/evidence").glob("*.json")]
        run = json.loads(tpl.read_text("utf8"))
        run["edaMeasurements"][0]["value"] = 1100.0
        tpl.write_text(json.dumps(run), "utf8")
        with self.assertRaisesRegex(ValueError, "EV-003"):
            evidence.import_manifest(updated, tpl, False)
        after = [(p.name, p.read_bytes()) for p in (self.root / ".sael/evidence").glob("*.json")]
        self.assertEqual(after, before)
        self.assertTrue(ORACLE["EDA-D05"]["expected"]["existingUnchanged"])

    def test_d05_conflict_maps_to_http_409(self):
        mod = adapter("EDA-D05")
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        updated, tpl = self.imported(model)
        before = {p.name: p.read_bytes() for p in (self.root / ".sael/evidence").glob("*.json")}
        run = json.loads(tpl.read_text("utf8"))
        run["edaMeasurements"][0]["value"] = 1100.0
        tpl.write_text(json.dumps(run), "utf8")
        result = mod.import_evidence_run(updated, tpl)
        self.assertEqual(result["status"], ORACLE["EDA-D05"]["expected"]["httpStatus"])
        self.assertFalse(result["complete"])
        self.assertEqual({p.name: p.read_bytes() for p in (self.root / ".sael/evidence").glob("*.json")}, before)

    def test_adapter_connects_evidence_run_manifest_import(self):
        mod = adapter("EDA-D04")
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        tpl = self.template(model)
        tpl.write_text(json.dumps(eda.normalize(model, tpl, "ART-T")), "utf8")
        dry = mod.import_evidence_run(model, tpl, dry_run=True)
        self.assertEqual((dry["status"], dry["written"]), (200, False))
        self.assertEqual(self.evidence_files(), [])
        created = mod.import_evidence_run(model, tpl)
        self.assertEqual((created["status"], created["written"], created["complete"]), (201, True, True))
        updated = model_loader.load(self.root)
        again = mod.import_evidence_run(updated, tpl)
        self.assertEqual((again["status"], again["existing"], again["written"]), (200, True, False))
        self.assertEqual(len(self.evidence_files()), 1)

    def test_adapter_maps_evidence_conflict_to_409_and_invalid_to_422(self):
        mod = adapter("EDA-D05")
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        updated, tpl = self.imported(model)
        before = [(p.name, p.read_bytes()) for p in (self.root / ".sael/evidence").glob("*.json")]
        run = json.loads(tpl.read_text("utf8"))
        run["edaMeasurements"][0]["value"] = 1100.0
        tpl.write_text(json.dumps(run), "utf8")
        conflict = mod.import_evidence_run(updated, tpl)
        self.assertEqual((conflict["status"], conflict["state"], conflict["complete"]), (409, "failed", False))
        self.assertEqual(conflict["diagnostics"][0]["code"], "conflict")
        self.assertEqual([(p.name, p.read_bytes()) for p in (self.root / ".sael/evidence").glob("*.json")], before)
        tpl.write_text(json.dumps(dict(run, profileId="other")), "utf8")
        self.assertEqual(mod.import_evidence_run(updated, tpl)["status"], 422)

    def test_d06_unknown_metric_is_missing_not_pass(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        updated, _ = self.imported(model)
        rows = eda.page(updated, self.req)["items"]
        self.assertEqual([r["status"] for r in rows], ["pass"])
        reqpath = self.root / ".sael/requirements" / (self.req + ".json")
        req = json.loads(reqpath.read_text("utf8"))
        req["edaConstraints"][0]["metric"] = "unknown_metric"
        reqpath.write_text(json.dumps(req), "utf8")
        rows = eda.page(model_loader.load(self.root), self.req)["items"]
        self.assertEqual([r["status"] for r in rows], ["missing"])
        self.assertNotIn("value", rows[0])

    def test_d06_unknown_unit_is_incomparable(self):
        c = dict(metric="timing", operator="<=", value=1, unit="ns", **CTX)
        r = eda.compare(c, dict(c, value=0, unit="furlong"))
        self.assertEqual(r["status"], "incomparable")
        self.assertNotIn("margin", r)

    def test_d07_no_external_execution_in_read_only_path(self):
        for name in ("eda_report.py", "evidence.py"):
            text = (ROOT / name).read_text("utf8")
            for token in ("subprocess", "os.system", "Popen"):
                self.assertNotIn(token, text, name)

    def test_d07_unauthorized_execution_is_rejected(self):
        mod = adapter("EDA-D07")
        with self.assertRaises(PermissionError):
            mod.run_external(["tool", "-version"], approved=False)


class SystemAcceptance(Base):
    def test_sys_93_01_detects_all_failure_kinds(self):
        mod = adapter("SYS-93-01")
        for kind in ("foreign_version", "truncated", "unit_mismatch", "duplicate_import", "tool_error"):
            self.assertIn(kind, mod.detectable_problems())

    def test_sys_93_01_tool_failure_never_commits(self):
        mod = adapter("SYS-93-01")
        data = b"metric,value,unit,instance,requirementId\ndelay,900,ps,top.u,REQ-1\n"
        capability = dict(adapterId="a", adapterVersion="1", toolName="t", supportedToolVersions=["1"],
                          formatVersions=["csv"], artifactKinds=["timing"], metrics=["delay"], readOnly=True, limitations=[])
        artifact = dict(artifactRef="A1", relativePath="r.csv", byteLength=len(data),
                        sha256=hashlib.sha256(data).hexdigest(), format="csv", mediaType="text/csv")
        manifest = dict(importId="I1", runId="R1", adapterId="a", adapterVersion="1", toolVersion="1",
                        snapshotId="S", profileId="P", compileDigest="d", inputArtifacts=[artifact], requestedKinds=["timing"])
        context = dict(snapshotId="S", profileId="P", instances=["top.u"], references=["REQ-1"])
        store = {}
        result = mod.import_report(manifest, {"r.csv": data}, capability, context, store, tool_error="exit code 2")
        self.assertEqual((result["state"], result["status"], result["complete"]), ("failed", 422, False))
        self.assertEqual(result["diagnostics"][0]["code"], "tool_error")
        self.assertEqual(store, {})

    def test_sys_93_01_four_defined_kinds_are_detected(self):
        mod = adapter("SYS-93-01")
        for kind in ("foreign_version", "truncated", "unit_mismatch", "duplicate_import"):
            self.assertIn(kind, mod.detectable_problems())

    def test_sys_93_01_duplicate_import_is_detected(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        updated, tpl = self.imported(model)
        self.assertTrue(evidence.import_manifest(updated, tpl, False)["existing"])

    def test_sys_93_02_foreign_profile_is_rejected(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        tpl = self.template(model)
        run = eda.normalize(model, tpl, "ART-T")
        tpl.write_text(json.dumps(dict(run, profileId="other")), "utf8")
        with self.assertRaises(ValueError):
            evidence.import_manifest(model, tpl, False)
        self.assertFalse((self.root / ".sael/evidence").exists())

    def test_sys_93_02_foreign_snapshot_is_rejected(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        tpl = self.template(model)
        run = eda.normalize(model, tpl, "ART-T")
        inputs = dict(run["inputs"], profileDigest="f" * 64)
        tpl.write_text(json.dumps(dict(run, inputs=inputs)), "utf8")
        result = evidence.import_manifest(model, tpl, True)
        self.assertEqual(result["state"], "stale")
        self.assertFalse(result["written"])

    def test_sys_93_02_foreign_snapshot_import_is_never_current(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        tpl = self.template(model)
        run = eda.normalize(model, tpl, "ART-T")
        tpl.write_text(json.dumps(dict(run, inputs=dict(run["inputs"], specDigest="f" * 64))), "utf8")
        updated = model_loader.load(self.root)
        self.assertEqual(evidence.import_manifest(updated, tpl, True)["state"], "stale")

    def test_sys_93_02_same_profile_and_snapshot_is_current(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        tpl = self.template(model)
        tpl.write_text(json.dumps(eda.normalize(model, tpl, "ART-T")), "utf8")
        result = evidence.import_manifest(model, tpl, True)
        self.assertEqual((result["state"], result["written"]), ("current", False))

    def test_sys_93_03_failed_import_keeps_canonical_data(self):
        model = self.csv_artifact([dict(metric="timing", value="900", unit="ps")])
        updated, tpl = self.imported(model)
        before = self.evidence_files()
        tpl.write_text(json.dumps(dict(json.loads(tpl.read_text("utf8")), seed=7)), "utf8")
        with self.assertRaises(ValueError):
            evidence.import_manifest(updated, tpl, False)
        self.assertEqual(self.evidence_files(), before)

    def test_sys_93_03_failed_interrupted_unsupported_are_explicit(self):
        mod = adapter("SYS-93-03")
        for state in ("failed", "partial", "unsupported"):
            self.assertIn(state, mod.IMPORT_STATES)

    def test_sys_93_04_unexecuted_cases_are_never_passed(self):
        self.assertIn("EDA-D04", ORACLE)
        self.assertIn("EDA-D05", ORACLE)
        result = eda_execution_record.execution_record(["executed", "unexecuted"], {"executed": "passed"})
        self.assertEqual(result["cases"]["unexecuted"], "not-run")
        self.assertFalse(result["passed"])
        self.assertEqual(result["oracleSha256"], hashlib.sha256(eda_execution_record.ORACLE.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
