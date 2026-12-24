"""Negative controls for the readiness auditor; not RTL/product acceptance tests."""
import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import validate_readiness_trace as checker


class TraceAuditTests(unittest.TestCase):
    def test_git_text_blob_hash_is_checkout_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "仕様.md"
            path.write_bytes("要求\r\n".encode("utf8"))
            windows = checker.blob_sha(path)
            path.write_bytes("要求\n".encode("utf8"))
            self.assertEqual(windows, checker.blob_sha(path))
            raw = "要求\n".encode("utf8")
            self.assertEqual(windows, hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest())
            path = Path(folder) / "data.bin"
            path.write_bytes(b"\r\n")
            binary = checker.blob_sha(path)
            path.write_bytes(b"\n")
            self.assertNotEqual(binary, checker.blob_sha(path))

    @classmethod
    def setUpClass(cls):
        cls.matrix = checker.read_json(ROOT / checker.MATRIX)

    def fresh(self):
        return copy.deepcopy(self.matrix)

    def find(self, data, group, uid):
        return next(x for x in data[group] if x["id"] == uid)

    def rejects(self, data, expected):
        result = checker.validate(ROOT, data)
        self.assertEqual("FAIL", result["structuralStatus"])
        self.assertEqual("NOT_READY", result["formalReadiness"])
        self.assertTrue(any(expected in msg for msg in result["errors"]), result["errors"])

    def test_valid_candidate_not_formally_ready(self):
        result = checker.validate(ROOT)
        self.assertEqual("PASS", result["structuralStatus"], result["errors"])
        self.assertEqual("NOT_READY", result["formalReadiness"])
        self.assertEqual(12, len(result["waves"]))

    def test_missing_acceptance(self):
        data = self.fresh()
        data["acceptance"].pop()
        self.rejects(data, "acceptance: missing=")

    def test_duplicate_requirement(self):
        data = self.fresh()
        data["requirements"].append(copy.deepcopy(data["requirements"][0]))
        self.rejects(data, "requirements: duplicate rows")

    def test_unknown_dev_ref(self):
        data = self.fresh()
        self.find(data, "acceptance", "AT-001")["devRefs"].append("DEV-999")
        self.rejects(data, "unknown devRefs")

    def test_unmapped_applicable_acceptance(self):
        data = self.fresh()
        self.find(data, "acceptance", "AT-001")["devRefs"] = []
        self.rejects(data, "applicable acceptance unmapped")

    def test_deferred_promotion(self):
        data = self.fresh()
        row = self.find(data, "acceptance", "AT-028")
        row.update(scope="MVP", targetStages=["MVP"], devRefs=["DEV-017"])
        self.rejects(data, "deferred acceptance promoted")

    def test_partial_promotion(self):
        data = self.fresh()
        self.find(data, "acceptance", "EXP-D05")["scope"] = "MVP"
        self.rejects(data, "partial acceptance promoted")

    def test_undecided_ui_scope(self):
        data = self.fresh()
        self.find(data, "requirements", "UI-006")["scope"] = "MVP"
        self.rejects(data, "scope must remain undecided")

    def test_later_rem_leak(self):
        data = self.fresh()
        self.find(data, "acceptance", "AT-001")["remRefs"].append("REM-041")
        self.rejects(data, "later REM mixed into MVP")

    def test_dependency_cycle(self):
        data = self.fresh()
        self.find(data, "devTasks", "DEV-001")["dependsOn"] = ["DEV-018"]
        self.rejects(data, "dependency cycle")

    def test_removed_reciprocal_link(self):
        data = self.fresh()
        self.find(data, "devTasks", "DEV-005")["acceptanceRefs"].remove("AT-001")
        self.rejects(data, "acceptance linkage is not reciprocal")

    def test_rem_mapping_drift(self):
        data = self.fresh()
        self.find(data, "devTasks", "DEV-005")["remRefs"].append("REM-003")
        self.rejects(data, "REM mapping differs")

    def test_no_fake_pass(self):
        data = self.fresh()
        self.find(data, "acceptance", "AT-001")["verdict"] = "PASS"
        self.rejects(data, "acceptance evidence must be not_run")

    def test_no_false_review(self):
        data = self.fresh()
        self.find(data, "requirements", "PRD-001")["reviewState"] = "approved"
        self.rejects(data, "candidate reviewState must be unreviewed")

    def test_wrong_source_line(self):
        data = self.fresh()
        self.find(data, "acceptance", "AT-001")["source"]["line"] += 1
        self.rejects(data, "source field source differs")

    def test_stale_source_and_new_declaration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for rel in self.matrix["sourceBlobs"]:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / rel, root / rel)
            with (root / "docs/05-acceptance.md").open("a", encoding="utf-8") as f:
                f.write("\n|AT-999|new operation|new expected|\n")
            result = checker.validate(root, self.fresh())
            self.assertEqual("FAIL", result["structuralStatus"])
            self.assertTrue(any("stale source blob" in x for x in result["errors"]))
            self.assertTrue(any("AT-999" in x for x in result["errors"]))

    def test_duplicate_json_key_is_invalid(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"scope":"MVP","scope":"LATER"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                checker.read_json(path)

    def test_strict_cli_blocks_formal_readiness(self):
        p = subprocess.run([sys.executable, str(ROOT / "tools/validate_readiness_trace.py"),
                            "--strict-readiness"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(2, p.returncode)
        self.assertEqual("NOT_READY", json.loads(p.stdout)["formalReadiness"])


if __name__ == "__main__":
    unittest.main()
