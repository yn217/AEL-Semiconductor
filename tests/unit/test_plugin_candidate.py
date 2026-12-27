"""EXT-150-C: plugin output validated as unapproved candidate."""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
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
    return pc.validate(json.dumps(r, ensure_ascii=False), REG, TARGET, "cdc.detect")


class T(unittest.TestCase):
    def test_ambiguous_json_and_blank_fields_rejected(self):
        for raw in ('{"snapshotId":"old","snapshotId":"new"}', '{"x":NaN}', None):
            with self.assertRaises(pc.Rejected):
                pc.validate(raw, REG, TARGET, "cdc.detect")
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
            pc.validate("{bad", REG, TARGET, "cdc.detect")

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

    def test_lone_surrogate_text_rejected(self):
        self.rej(lambda r: r["results"][0].update(message="\ud800"), "INVALID_TEXT")
        bad = json.dumps(dict(RESP, results=[dict(RESULT, message="\ud800")]))
        with self.assertRaises(pc.Rejected) as c:
            pc.validate(bad, REG, TARGET, "cdc.detect")
        self.assertEqual(c.exception.code, "INVALID_TEXT")

    def test_requested_capability_must_match_response(self):
        reg = dict(REG, capabilities=["cdc.detect", "rtl.analyze"])
        with self.assertRaises(pc.Rejected) as c:
            pc.validate(json.dumps(RESP), reg, TARGET, "rtl.analyze")
        self.assertEqual(c.exception.code, "CAPABILITY_MISMATCH")
        self.assertEqual(pc.validate(json.dumps(RESP), reg, TARGET, "cdc.detect")["capability"], "cdc.detect")

    def test_raw_response_bytes_kept_exactly(self):
        raw = '{ "pluginId" : "ael.analyzer.cdc",\n "pluginVersion":"1.0.0", "snapshotId":"SNAPSHOT-00231", ' \
              '"capability":"cdc.detect","results":[ ' + json.dumps(RESULT) + ' ] }'
        c = pc.validate(raw.encode("utf-8"), REG, TARGET, "cdc.detect")
        self.assertEqual(c["rawResponse"], raw)
        self.assertEqual(c["rawDigest"], "sha256-" + hashlib.sha256(raw.encode("utf-8")).hexdigest())

    def test_references_must_exist_in_snapshot_index(self):
        index = {"rtl": {"SIG-1"}}
        self.assertEqual(pc.validate(json.dumps(RESP), REG, TARGET, "cdc.detect", index)["state"], "candidate")
        bad = dict(RESP, results=[dict(RESULT, references=[{"type": "rtl", "entityId": "SIG-9"}])])
        with self.assertRaises(pc.Rejected) as c:
            pc.validate(json.dumps(bad), REG, TARGET, "cdc.detect", index)
        self.assertEqual(c.exception.code, "UNKNOWN_REFERENCE")
        self.assertEqual(c.exception.pointer, "/results/0/references/0")

    def test_repeated_submission_is_rejected(self):
        ledger = set()
        c = run()
        pc.admit(ledger, c)
        with self.assertRaises(pc.Rejected) as e:
            pc.admit(ledger, dict(c))
        self.assertEqual(e.exception.code, "DUPLICATE_SUBMISSION")
        self.assertEqual(len(ledger), 1)

    def test_overflowing_number_rejected(self):
        raw = json.dumps(RESP).replace('"stages": 0', '"stages": 1e999')
        with self.assertRaises(pc.Rejected) as c:
            pc.validate(raw, REG, TARGET, "cdc.detect")
        self.assertEqual(c.exception.code, "INVALID_JSON")

    def test_reference_unknown_key_and_hierarchy_type(self):
        self.rej(lambda r: r["results"][0]["references"][0].update(approved=True), "UNKNOWN_FIELD")
        self.rej(lambda r: r["results"][0]["references"][0].update(hierarchy=5), "INVALID_TYPE")
        r = copy.deepcopy(RESP)
        r["results"][0]["references"][0]["hierarchy"] = "top.u_dma.req_valid"
        self.assertEqual(pc.validate(json.dumps(r), REG, TARGET, "cdc.detect")["state"], "candidate")

    def test_deeply_nested_json_rejected(self):
        raw = '{"x":' + "[" * 200000 + "]" * 200000 + "}"
        with self.assertRaises(pc.Rejected) as c:
            pc.validate(raw, REG, TARGET, "cdc.detect")
        self.assertEqual(c.exception.code, "INVALID_JSON")


if __name__ == "__main__":
    unittest.main()
