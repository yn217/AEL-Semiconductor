"""PRD-012 / AT-011 / AT-025: CLI failures are reproducible and do not echo input values."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.cli import runtime_diagnostics


class OfflineFailureDiagnostics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = shutil.copytree(ROOT / "examples/sync_fifo", Path(tmp.name) / "fifo")

    def check(self, seed):
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(self.project),
             "--format", "json", "check", "--strict"],
            capture_output=True, encoding="utf-8", timeout=90,
            env=dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONUTF8="1"))
        return result.returncode, result.stdout, result.stderr

    def test_invalid_schema_does_not_echo_values_and_is_stable(self):
        path = self.project / ".sael/requirements/REQ-FIFO-003.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        secret = "sensitive-test-value-8321"
        record["title"] = [secret]
        path.write_text(json.dumps(record), encoding="utf-8")
        first, second = self.check(1), self.check(42)
        self.assertEqual(first, second)
        self.assertEqual(first[0], 2)
        self.assertNotIn(secret, first[1] + first[2])
        self.assertIn("SCH-001", first[1])
        self.assertIn("schema constraint failed", first[1])
        self.assertIn('$.title', first[1])

    def test_schema_location_redacts_dynamic_keys(self):
        from jsonschema import Draft202012Validator
        from sael.source.model_loader import _schema_error_location
        secret = 'private-user-provided-key'
        schema = {'type': 'object', 'properties': {'extensions': {
            'type': 'object', 'additionalProperties': {'type': 'integer'}}}}
        error = next(Draft202012Validator(schema).iter_errors({'extensions': {secret: 'private-value'}}))
        location = _schema_error_location(error)
        self.assertEqual(location, '$.extensions.*')
        self.assertNotIn(secret, location)

    def test_duplicate_key_does_not_echo_key(self):
        path = self.project / ".sael/requirements/REQ-FIFO-003.json"
        secret = "sensitive-test-key-8321"
        path.write_text('{"' + secret + '":1,"' + secret + '":2}', encoding="utf-8")
        code, out, err = self.check(1)
        self.assertEqual(code, 2)
        self.assertNotIn(secret, out + err)

    def test_missing_link_is_a_violation(self):
        (self.project / ".sael/traces/TR-RTL-003-A.json").unlink()
        first, second = self.check(1), self.check(42)
        self.assertEqual(first, second)
        code, out, err = first
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(any(d["ruleId"] == "TRC-001" and d["entityId"] == "REQ-FIFO-003-A" and d["blocking"]
                            for d in json.loads(out)["diagnostics"]))
        coverage = subprocess.run(
            [sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(self.project),
             "--format", "json", "coverage"], capture_output=True, encoding="utf-8", timeout=90,
            env=dict(os.environ, PYTHONUTF8="1"))
        self.assertEqual(coverage.returncode, 0, coverage.stderr)
        rows = json.loads(coverage.stdout)["data"]["rows"]
        matching = [r for r in rows if r["requirementId"] == "REQ-FIFO-003-A"]
        self.assertTrue(matching)
        self.assertTrue(all(not r["implementation"] for r in matching))

    def test_doctor_does_not_echo_import_exception(self):
        with patch.object(runtime_diagnostics.metadata, "version", return_value="1"), \
             patch.object(runtime_diagnostics, "import_module", side_effect=ImportError("sensitive-test-value")):
            result = runtime_diagnostics.diagnose()
        self.assertFalse(result["available"])
        self.assertNotIn("sensitive-test-value", json.dumps(result))
        self.assertTrue(all(d["detail"] == "ImportError" for d in result["dependencies"]))


if __name__ == "__main__":
    unittest.main()
