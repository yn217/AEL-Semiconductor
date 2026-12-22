import copy
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import eda_adapter as ad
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


if __name__ == "__main__":
    unittest.main()
