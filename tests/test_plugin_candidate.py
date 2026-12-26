"""EXT-150-C: plugin output validated as unapproved candidate."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import plugin_candidate as pc

REG = {"pluginId": "ael.analyzer.cdc", "version": "1.0.0", "capabilities": ["cdc.detect"]}
TARGET = {"snapshotId": "SNAPSHOT-00231"}
RESULT = {"resultId": "R-1", "ruleId": "CDC-001", "severity": "error", "message": "m",
          "references": [{"type": "rtl", "entityId": "SIG-1"}], "evidence": {"stages": 0}}
RESP = {"pluginId": "ael.analyzer.cdc", "pluginVersion": "1.0.0", "snapshotId": "SNAPSHOT-00231",
        "capability": "cdc.detect", "results": [RESULT]}


def run(mut=None):
    r = copy.deepcopy(RESP)
    if mut:
        mut(r)
    return pc.validate(json.dumps(r, ensure_ascii=False), REG, TARGET)


class T(unittest.TestCase):
    def test_ambiguous_json_and_blank_fields_rejected(self):
        for raw in ('{"snapshotId":"old","snapshotId":"new"}', '{"x":NaN}', None):
            with self.assertRaises(pc.Rejected):
                pc.validate(raw, REG, TARGET)
        self.rej(lambda r: r["results"][0].update(message="  "), "INVALID_TYPE")

    def rej(self, mut, code):
        with self.assertRaises(pc.Rejected) as c:
            run(mut)
        self.assertEqual(c.exception.code, code)

    def test_normal_keeps_raw_version_plugin(self):
        c = run()
        self.assertEqual((c["pluginId"], c["pluginVersion"], c["snapshotId"]),
                         ("ael.analyzer.cdc", "1.0.0", "SNAPSHOT-00231"))
        self.assertEqual(json.loads(c["rawResponse"])["results"][0], RESULT)
        self.assertEqual(c["state"], "candidate")
        self.assertIsNone(c["approval"])
        self.assertTrue(c["rawDigest"].startswith("sha256-"))

    def test_bad_types(self):
        self.rej(lambda r: r["results"][0].update(severity="fatal"), "INVALID_VALUE")
        self.rej(lambda r: r["results"][0].update(message=5), "INVALID_TYPE")
        self.rej(lambda r: r.update(results={}), "INVALID_TYPE")
        self.rej(lambda r: r["results"][0].update(references=[{"type": "x", "entityId": "a"}]), "INVALID_REFERENCE")
        self.rej(lambda r: r["results"][0].update(evidence=[]), "INVALID_TYPE")
        self.rej(lambda r: r["results"].append(copy.deepcopy(RESULT)), "DUPLICATE_RESULT")
        with self.assertRaises(pc.Rejected):
            pc.validate("{bad", REG, TARGET)

    def test_version_and_snapshot_mismatch(self):
        self.rej(lambda r: r.update(pluginVersion="2.0.0"), "VERSION_MISMATCH")
        self.rej(lambda r: r.update(snapshotId="SNAPSHOT-9"), "SNAPSHOT_MISMATCH")
        self.rej(lambda r: r.update(pluginId="other.plugin"), "PLUGIN_MISMATCH")

    def test_undeclared_capability(self):
        self.rej(lambda r: r.update(capability="rtl.write"), "UNDECLARED_CAPABILITY")

    def test_direct_write_fields_rejected(self):
        self.rej(lambda r: r.update(approvedLinks=[{"a": 1}]), "UNKNOWN_FIELD")
        self.rej(lambda r: r["results"][0].update(status="approved"), "UNKNOWN_FIELD")
        self.rej(lambda r: r.update(evidenceRun={}), "UNKNOWN_FIELD")

    def test_generation_and_approval_separate(self):
        c = run()
        before = copy.deepcopy(c)
        d = pc.approve(c, "yn217")
        self.assertEqual(c, before)
        self.assertEqual(d["rawDigest"], c["rawDigest"])
        self.assertEqual(d["decision"], "approved")
        with self.assertRaises(pc.Rejected):
            pc.approve(c, "")


if __name__ == "__main__":
    unittest.main()
