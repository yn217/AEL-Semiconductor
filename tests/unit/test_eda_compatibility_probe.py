import hashlib
import json
import unittest
from sael.integration.eda_compatibility_probe import inspect_artifact, comparable


def metadata(raw, **extra):
    return dict(sha256=hashlib.sha256(raw).hexdigest(), toolName="fixture",
                toolVersion="1.0", snapshotId="s", profileId="p",
                compileDigest="c", conditionsDigest="d", **extra)


class CompatibilityTests(unittest.TestCase):
    def test_csv_and_bad_format(self):
        raw = b"metric,value,unit,instance,requirementId\narea,2,um2,u1,R1\n"
        meta = metadata(raw, formatId="ael-eda-csv", formatVersion="1")
        result = inspect_artifact(raw, meta)
        self.assertEqual(result["status"], "experimental")
        self.assertEqual(result["records"][0]["rawLocator"]["line"], 2)
        bad = b"wrong,columns\n"
        self.assertEqual(inspect_artifact(bad, metadata(bad, formatId="ael-eda-csv",
                                                       formatVersion="1"))["status"], "unsupported")
        self.assertEqual(inspect_artifact(bad, meta)["status"], "invalid")

    def test_sarif_identity_and_scope(self):
        raw = json.dumps({"version":"2.1.0", "runs":[{"tool":{"driver":{
            "name":"fixture","version":"1.0"}}, "results":[]}]}).encode()
        meta = metadata(raw, formatId="sarif", formatVersion="2.1.0")
        self.assertEqual(inspect_artifact(raw, meta)["analysisStatus"], "unverified")
        self.assertEqual(inspect_artifact(raw, dict(meta, toolVersion="2"))["status"], "unsupported")
        self.assertEqual(comparable(meta, dict(meta, compileDigest="other"))["status"], "incomparable")
        self.assertEqual(comparable(meta, {})["status"], "unknown")
        self.assertEqual(comparable(meta, meta)["status"], "scope_match")
