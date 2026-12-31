import copy
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import eda_adapter as ad
import eda_adapter as adapter
import eda_adapter
import eda_report

DATA = b"a,b\n1,2\n"
CAP = dict(adapterId="ad1", adapterVersion="1", toolName="sta-x", supportedToolVersions=["2.0"],
           formatVersions=["csv-1"], artifactKinds=["timing"], metrics=["wns"], readOnly=True, limitations=[])
RAW = dict(artifactRef="A1", relativePath="reports/a.csv", byteLength=len(DATA),
           sha256=hashlib.sha256(DATA).hexdigest(), format="csv-1", mediaType="text/csv")
MAN = dict(importId="I1", adapterId="ad1", adapterVersion="1", toolVersion="2.0", runId="R1", snapshotId="S",
           profileId="P", compileDigest="d", inputArtifacts=[RAW], requestedKinds=["timing"])


class AdapterTests(unittest.TestCase):
    def test_capability(self):
        self.assertEqual(ad.validate_capability(CAP), [])
        bad = dict(CAP, readOnly=False)
        self.assertTrue(ad.validate_capability(bad))
        self.assertTrue(ad.validate_capability({k: v for k, v in CAP.items() if k != "metrics"}))

    def test_support_not_by_tool_name_alone(self):
        self.assertEqual(ad.supports(CAP, "sta-x", "2.0", "csv-1", "timing")["status"], "supported")
        r = ad.supports(CAP, "sta-x", "9.9", "csv-1", "timing")
        self.assertEqual((r["status"], r["reasons"]), ("unsupported", ["toolVersion"]))
        self.assertEqual(ad.supports(CAP, "other", "2.0", "csv-1", "timing")["status"], "unsupported")
        self.assertEqual(ad.supports({}, "sta-x", "2.0", "csv-1", "timing")["status"], "unknown")

    def test_raw_artifact(self):
        self.assertEqual(ad.validate_raw_artifact(RAW, DATA), ([], True))
        errs, complete = ad.validate_raw_artifact(RAW, DATA[:-3])
        self.assertFalse(complete)
        self.assertTrue(errs)
        errs, complete = ad.validate_raw_artifact(RAW, b"x" * len(DATA))
        self.assertIn("sha256 mismatch", errs)
        self.assertTrue(ad.validate_raw_artifact(dict(RAW, relativePath="../x"))[0])
        self.assertTrue(ad.validate_raw_artifact(dict(RAW, relativePath="C:/x"))[0])
        self.assertTrue(ad.validate_raw_artifact(dict(RAW, sha256="ABC"))[0])
        self.assertFalse(ad.validate_raw_artifact(RAW)[1])

    def test_manifest(self):
        self.assertEqual(ad.validate_manifest(MAN, CAP, "S", "P"), [])
        self.assertIn("snapshot mismatch", ad.validate_manifest(MAN, CAP, "S2", "P"))
        self.assertIn("profile mismatch", ad.validate_manifest(MAN, CAP, "S", "P2"))
        self.assertIn("unsupported toolVersion", ad.validate_manifest(dict(MAN, toolVersion="3"), CAP))
        self.assertIn("unsupported kind power", ad.validate_manifest(dict(MAN, requestedKinds=["power"]), CAP))
        self.assertTrue(ad.validate_manifest(dict(MAN, inputArtifacts=[RAW, RAW]), CAP))
        no_run = {k: v for k, v in MAN.items() if k != "runId"}
        self.assertEqual(ad.validate_manifest(no_run, CAP), [])
        self.assertTrue(ad.validate_manifest({}, CAP))

    def test_idempotent_and_conflict(self):
        reg = {}
        self.assertEqual(ad.register(reg, MAN)["status"], 201)
        self.assertEqual(ad.register(reg, copy.deepcopy(MAN))["status"], 200)
        self.assertEqual(ad.register(reg, dict(MAN, compileDigest="e"))["status"], 409)

    def test_evidence(self):
        item = dict(kind="timing", recordRef="r1", rawArtifactRef="A1", rawLocator=dict(line=2), unit="ps",
                    quality="measured", diagnostics=[], scopeDigest="s")
        self.assertEqual(ad.validate_evidence(item, {"A1"}), [])
        self.assertIn("unknown rawArtifactRef", ad.validate_evidence(item, set()))
        self.assertTrue(ad.validate_evidence(dict(item, rawLocator={}), {"A1"}))
        self.assertTrue(ad.validate_evidence(dict(item, rawLocator=dict(line=0)), {"A1"}))

    def test_unit_conversion_keeps_original(self):
        r = ad.convert("1500", "ps", "ns", eda_report.UNITS)
        self.assertEqual((r["status"], float(r["value"]), r["original"]["unit"]), ("converted", 1.5, "ps"))
        self.assertEqual(ad.convert("1", "furlong", "ns", eda_report.UNITS)["status"], "unknown")
        self.assertEqual(ad.convert("1", "ps", "MHz", eda_report.UNITS)["status"], "unknown")

    def test_execution_denied_without_approval(self):
        self.assertFalse(ad.authorize_execution(dict(id="x"), set())["allowed"])
        self.assertTrue(ad.authorize_execution(dict(id="x"), {"x"})["allowed"])


IMPORT_CAP = dict(adapterId="a", adapterVersion="1", toolName="t", supportedToolVersions=["1.0"],
                  formatVersions=["csv"], artifactKinds=["timing"], metrics=["delay"], readOnly=True, limitations=[])
CTX = dict(snapshotId="s1", profileId="p", instances=["top.u"], references=["REQ-1"])
HEAD = "metric,value,unit,instance,requirementId\n"


def make(rows):
    data = (HEAD + rows).encode()
    manifest = dict(importId="i1", runId="r1", adapterId="a", adapterVersion="1", toolVersion="1.0", snapshotId="s1",
                    profileId="p", compileDigest="d", requestedKinds=["timing"],
                    inputArtifacts=[dict(artifactRef="A1", relativePath="r.csv", byteLength=len(data),
                                         sha256=hashlib.sha256(data).hexdigest(), format="csv",
                                         mediaType="text/csv")])
    return manifest, {"r.csv": data}


class EdaAdapterTests(unittest.TestCase):
    def run_import(self, rows="delay,1,ns,top.u,REQ-1\n", store=None, cap=IMPORT_CAP, ctx=CTX, **kw):
        manifest, files = make(rows)
        return adapter.import_report(manifest, files, cap, ctx, {} if store is None else store, **kw)

    def test_commit_walks_all_states_and_keeps_units(self):
        store = {}
        r = self.run_import(store=store, rows="delay,1500,ps,top.u,REQ-1\n")
        self.assertEqual(r["stages"], list(adapter.STATES))
        self.assertEqual(r["state"], "committed")
        rec = r["records"][0]
        self.assertEqual((rec["originalValue"], rec["originalUnit"]), ("1500", "ps"))
        self.assertEqual(float(rec["normalizedValue"]), 1.5e-9)
        self.assertIn("r1", store)

    def test_dry_run_leaves_store_untouched(self):
        store = {}
        r = self.run_import(store=store, dry_run=True)
        self.assertEqual(r["state"], "committed")
        self.assertEqual(store, {})

    def test_partial_preserves_raw_refs_and_out_of_scope(self):
        r = self.run_import(rows="delay,1,ns,top.u,REQ-1\nx,n/a,ns,top.u,REQ-1\ny,1,bogus,top.u,REQ-1\nz,1,ns,other,REQ-1\n")
        self.assertEqual(r["state"], "partial")
        self.assertEqual([o["reason"] for o in r["outOfScope"]], ["unit", "unit", "instance"])
        self.assertEqual(r["rawArtifacts"][0]["artifactRef"], "A1")
        self.assertEqual(len(r["records"]), 1)

    def test_truncated_not_accepted(self):
        r = self.run_import(complete=False)
        self.assertEqual((r["state"], r["complete"]), ("failed", False))
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        files["r.csv"] = files["r.csv"][:-5]
        r = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})
        self.assertEqual(r["diagnostics"][0]["code"], "truncated")

    def test_validation_order_and_failures(self):
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        manifest["inputArtifacts"][0]["relativePath"] = "../r.csv"
        r = adapter.import_report(manifest, {"../r.csv": files["r.csv"]}, IMPORT_CAP, CTX, {})
        self.assertEqual(r["diagnostics"][0]["code"], "path")
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        r = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {}, max_bytes=3)
        self.assertEqual(r["diagnostics"][0]["code"], "capacity")
        files["r.csv"] = files["r.csv"].replace(b"1,", b"2,")
        self.assertEqual(adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})["diagnostics"][0]["code"], "hash")
        bad = dict(IMPORT_CAP, supportedToolVersions=["9"])
        self.assertEqual(adapter.import_report(manifest, files, bad, CTX, {})["diagnostics"][0]["code"], "hash")

    def test_unsupported_version_and_format(self):
        r = self.run_import(cap=dict(IMPORT_CAP, supportedToolVersions=["2.0"]))
        self.assertEqual(r["diagnostics"][0]["code"], "unsupported")
        r = self.run_import(cap=dict(IMPORT_CAP, formatVersions=["xml"]))
        self.assertEqual(r["diagnostics"][0]["code"], "unsupported")

    def test_bad_header_fails_at_parse(self):
        manifest, _ = make("")
        data = b"a,b\n1,2\n"
        manifest["inputArtifacts"][0].update(byteLength=len(data), sha256=hashlib.sha256(data).hexdigest())
        r = adapter.import_report(manifest, {"r.csv": data}, IMPORT_CAP, CTX, {})
        self.assertEqual((r["state"], r["failedStage"]), ("failed", "parsed"))

    def test_missing_manifest_fields_are_rejected(self):
        for field in ("adapterVersion", "compileDigest", "requestedKinds", "importId", "snapshotId"):
            manifest, files = make("delay,1,ns,top.u,REQ-1\n")
            del manifest[field]
            store = {}
            r = adapter.import_report(manifest, files, IMPORT_CAP, CTX, store)
            self.assertEqual((r["state"], r["diagnostics"][0]["code"]), ("failed", "manifest"), field)
            self.assertIn("missing " + field, r["diagnostics"][0]["errors"])
            self.assertEqual(store, {})

    def test_missing_media_type_is_rejected(self):
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        del manifest["inputArtifacts"][0]["mediaType"]
        r = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})
        self.assertEqual(r["diagnostics"][0]["code"], "manifest")
        self.assertIn("inputArtifacts[0]: missing mediaType", r["diagnostics"][0]["errors"])

    def test_invalid_capability_and_unrequestable_kind_fail(self):
        r = self.run_import(cap=dict(IMPORT_CAP, readOnly=False))
        self.assertEqual(r["diagnostics"][0]["code"], "manifest")
        r = self.run_import(cap=dict(IMPORT_CAP, artifactKinds=["power"]))
        self.assertEqual(r["diagnostics"][0]["code"], "unsupported")
        r = self.run_import(cap=dict(IMPORT_CAP, adapterVersion="2"))
        self.assertEqual(r["diagnostics"][0]["code"], "unsupported")

    def test_fsdb_is_unsupported_even_if_declared(self):
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        manifest["inputArtifacts"][0]["format"] = "fsdb"
        cap = dict(IMPORT_CAP, formatVersions=["csv", "fsdb"])
        self.assertEqual(adapter.supports(cap, cap["toolName"], "1.0", "fsdb", "timing")["status"], "unsupported")
        self.assertEqual(adapter.classify(cap, "1.0", "fsdb")["status"], "unsupported")
        r = adapter.import_report(manifest, files, cap, CTX, {})
        self.assertEqual((r["state"], r["diagnostics"][0]["code"]), ("failed", "unsupported"))
        self.assertIn("FSDB", r["diagnostics"][0]["message"])

    def test_raw_artifacts_keep_all_six_fields(self):
        r = self.run_import()
        self.assertEqual(sorted(r["rawArtifacts"][0]), sorted(adapter.RAW_FIELDS))
        self.assertEqual(r["rawArtifacts"][0]["mediaType"], "text/csv")

    def test_records_are_normalized_evidence_with_raw_locator(self):
        r = self.run_import(rows="delay,1500,ps,top.u,REQ-1\ndelay,2,ns,top.u,REQ-1\n")
        refs = {a["artifactRef"] for a in r["rawArtifacts"]}
        for rec in r["records"]:
            self.assertEqual(adapter.validate_evidence(rec, refs), [])
            self.assertEqual(sorted(adapter.EVIDENCE_FIELDS), sorted(set(adapter.EVIDENCE_FIELDS) & set(rec)))
        self.assertEqual([rec["rawLocator"] for rec in r["records"]], [dict(line=2), dict(line=3)])
        self.assertEqual([rec["unit"] for rec in r["records"]], ["ps", "ns"])
        self.assertEqual(len({rec["recordRef"] for rec in r["records"]}), 2)

    def test_scope_digest_depends_on_snapshot_scope(self):
        a = self.run_import()["records"][0]["scopeDigest"]
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        manifest["compileDigest"] = "d2"
        b = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})["records"][0]["scopeDigest"]
        self.assertNotEqual(a, b)

    def test_empty_metric_is_out_of_scope_not_evidence(self):
        r = self.run_import(rows=",1,ns,top.u,REQ-1\ndelay,1,ns,top.u,REQ-1\n")
        self.assertEqual((r["state"], len(r["records"])), ("partial", 1))
        self.assertEqual(r["outOfScope"][0]["reason"], "evidence")
        self.assertEqual(r["outOfScope"][0]["rawLocator"], dict(line=2))

    def test_detectable_problems_are_each_produced(self):
        problems = adapter.detectable_problems()
        self.assertEqual(sorted(problems), ["duplicate_import", "foreign_version", "tool_error", "truncated", "unit_mismatch"])
        self.assertEqual(self.run_import(cap=dict(IMPORT_CAP, supportedToolVersions=["2"]))["diagnostics"][0]["code"],
                         problems["foreign_version"])
        self.assertEqual(self.run_import(complete=False)["diagnostics"][0]["code"], problems["truncated"])
        self.assertEqual(self.run_import(rows="m,1,bogus,top.u,REQ-1\n")["outOfScope"][0]["reason"],
                         problems["unit_mismatch"])
        store = {}
        self.run_import(store=store)
        self.assertTrue(self.run_import(store=store)["replayed"])
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        failed = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {}, tool_error="explicit failure")
        self.assertEqual(failed["diagnostics"][0]["code"], problems["tool_error"])

    def test_snapshot_profile_and_reference_mismatch(self):
        self.assertEqual(self.run_import(ctx=dict(CTX, snapshotId="s2"))["diagnostics"][0]["code"], "snapshot-profile")
        self.assertEqual(self.run_import(ctx=dict(CTX, profileId="q"))["state"], "failed")
        r = self.run_import(ctx=dict(CTX, references=[]))
        self.assertEqual(r["diagnostics"][0]["code"], "reference")

    def test_failure_does_not_store(self):
        store = {}
        self.run_import(store=store, ctx=dict(CTX, snapshotId="s2"))
        self.assertEqual(store, {})

    def test_idempotent_and_conflict(self):
        store = {}
        first = self.run_import(store=store)
        again = self.run_import(store=store)
        self.assertEqual((again["status"], again["replayed"], again["state"]), (200, True, "committed"))
        self.assertEqual(len(store), 1)
        other = "delay,2,ns,top.u,REQ-1\n"
        manifest, files = make(other)
        conflict = adapter.import_report(manifest, files, IMPORT_CAP, CTX, store)
        self.assertEqual(conflict["status"], 409)
        self.assertEqual(store["r1"]["manifestDigest"], first["manifestDigest"])
        self.assertEqual(adapter.import_report(manifest, files, IMPORT_CAP, CTX, store, dry_run=True)["status"], 409)

    def test_old_snapshot_is_history_not_current(self):
        r = self.run_import()
        self.assertEqual(adapter.judgment(r, CTX), "current")
        self.assertEqual(adapter.judgment(r, dict(CTX, snapshotId="s2")), "history")
        self.assertEqual(adapter.judgment(r, dict(CTX, profileId="q")), "history")
        part = self.run_import(rows="x,n/a,ns,top.u,REQ-1\n")
        self.assertEqual(adapter.judgment(part, CTX), "unknown")
        self.assertEqual(adapter.judgment(self.run_import(complete=False), CTX), "unknown")

    def test_unknown_metric_value_never_zero(self):
        r = self.run_import(rows="m,,ns,top.u,REQ-1\n")
        self.assertEqual(r["records"], [])
        self.assertEqual(r["outOfScope"][0]["reason"], "unit")


EDA_CTX = dict(scope="top", mode="m", corner="ss", domain="clk", conditionsDigest="d")


class Model:
    profile = "default"
    records = {"REQ-1": dict(kind="Requirement", id="REQ-1", edaConstraints=[
        dict(metric="fmax", profiles=["default"], unit="ns", operator="<=", value=2, **EDA_CTX),
        dict(metric="power", profiles=["default"], unit="mW", operator="<=", value=2, **EDA_CTX)])}
    by_kind = {"EvidenceRun": [dict(id="EV-1", runId="r1", profileId="default", tool=dict(name="sta", version="2"),
        edaMeasurements=[dict(requirementId="REQ-1", metric="fmax", value=1.0, unit="ns", scope="top",
                              mode="m", corner="ss", domain="clk", conditionsDigest="d", method="measured",
                              sourceLine=2, artifactId="ART-1")])],
               "Requirement": []}
    runs = {"EV-1": "current"}


class T(unittest.TestCase):
    def test_malformed_import_id_and_reference_return_diagnostics(self):
        manifest, files = make("delay,1,ps,top.u,REQ-1\n")
        manifest["runId"] = ["invalid"]
        result = eda_adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})
        self.assertEqual((result["status"], result["state"]), (422, "failed"))
        item = dict(kind="timing", recordRef="r1", rawArtifactRef=[], rawLocator=dict(line=2),
                    unit="ps", quality="normalized", diagnostics=[], scopeDigest="s")
        self.assertIn("unknown rawArtifactRef", eda_adapter.validate_evidence(item, set()))

    def test_hash_failure_retains_declared_source_without_committing(self):
        manifest, files = make("delay,1,ps,top.u,REQ-1\n")
        manifest["inputArtifacts"][0]["sha256"] = "0" * 64
        store = {}
        result = eda_adapter.import_report(manifest, files, IMPORT_CAP, CTX, store)
        self.assertEqual(result["diagnostics"][0]["code"], "hash")
        self.assertEqual(result["rawArtifacts"][0]["artifactRef"], manifest["inputArtifacts"][0]["artifactRef"])
        self.assertFalse(result["complete"])
        self.assertEqual(store, {})

    def test_read_only_capability(self):
        self.assertTrue(eda_adapter.CAPABILITY["readOnly"])

    def test_execution_refused_without_approval(self):
        for req in (None, {}, {"runnerId": "x"}):
            with self.assertRaises(PermissionError):
                eda_adapter.authorize_execution(req)
        with self.assertRaises(PermissionError):
            eda_adapter.authorize_execution({"runnerId": "x", "shell": "rm"}, {"x"})
        with self.assertRaises(PermissionError):
            eda_adapter.authorize_execution({"runnerId": "x", "env": {}}, {"x"})
        self.assertEqual(eda_adapter.authorize_execution({"runnerId": "x"}, {"x"}), "x")

    def test_every_forbidden_request_field_is_rejected(self):
        for key in eda_adapter.FORBIDDEN_KEYS:
            with self.assertRaises(PermissionError, msg=key):
                eda_adapter.authorize_execution({"runnerId": "x", key: "v"}, {"x"})
        with self.assertRaises(PermissionError):
            eda_adapter.authorize_execution({"runnerId": "other"}, {"x"})
        self.assertIn("license", eda_adapter.FORBIDDEN_KEYS)
        self.assertIn("env", eda_adapter.FORBIDDEN_KEYS)

    def test_license_info_in_manifest_is_not_echoed_into_import_result(self):
        import json
        manifest, files = make("delay,1,ps,top.u,REQ-1\n")
        secret = "LICENSE-SECRET-5280@host"
        manifest = dict(manifest, licenseInfo=secret, env=dict(LM_LICENSE_FILE=secret))
        ctx = dict(snapshotId="s1", profileId="p", instances=["top.u"], references=["REQ-1"])
        result = eda_adapter.import_report(manifest, files, IMPORT_CAP, ctx, {})
        self.assertNotIn(secret, json.dumps(result))

    def test_summary_never_passes_requirement(self):
        Model.by_kind["Requirement"] = [Model.records["REQ-1"]]
        s = eda_adapter.summary(Model, "REQ-1")
        self.assertEqual(s["requirementStatus"], "unknown")
        self.assertEqual(s["acquiredMetrics"], ["fmax"])
        self.assertEqual(s["missingMetrics"], ["power"])
        self.assertEqual(s["metrics"][0]["original"], dict(value=1.0, unit="ns"))
        self.assertEqual(s["metrics"][0]["tool"]["version"], "2")

    def test_unknown_requirement(self):
        with self.assertRaises(ValueError):
            eda_adapter.summary(Model, "NOPE")


if __name__ == "__main__":
    unittest.main()
