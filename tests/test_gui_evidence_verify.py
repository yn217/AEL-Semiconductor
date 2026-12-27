import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.gui_evidence_verify import verify_run_evidence


class GuiEvidenceTest(unittest.TestCase):
    def test_pass_requires_execution_evidence_and_rejects_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def digest_file(name, content):
                (root / name).write_bytes(content)
                return hashlib.sha256(content).hexdigest()
            image = digest_file("screen.png", b"image")
            run = dict(runId="R1", result="PASS", screenshotDigest=image,
                       evidenceFiles={"screenshotDigest": "screen.png"})
            self.assertIn("PASS_WITHOUT_EXECUTION_EVIDENCE", verify_run_evidence([run], root)["runs"][0]["errors"])
            content = b"x" * (1024 * 1024 - 10) + b"\nAuthorization: Bearer " + b"a" * 32
            log = digest_file("run.log", content)
            run.update(logDigest=log)
            run["evidenceFiles"]["logDigest"] = "run.log"
            errors = verify_run_evidence([run], root)["runs"][0]["errors"]
            self.assertIn("logDigest:POSSIBLE_SECRET", errors)
            self.assertNotIn("Bearer", str(errors))
            run["logDigest"] = digest_file("run.log", b"")
            self.assertIn("logDigest:EMPTY_FILE", verify_run_evidence([run], root)["runs"][0]["errors"])

    def test_checks_bytes_and_rejects_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "evidence"
            root.mkdir()
            (root / "run.log").write_bytes(b"result")
            (root.parent / "outside.log").write_bytes(b"result")
            digest = hashlib.sha256(b"result").hexdigest()
            run = dict(runId="R1", result="PASS", logDigest=digest,
                       evidenceFiles={"logDigest": "run.log"})
            self.assertEqual(verify_run_evidence([run], root)["status"], "VERIFIED")
            for changes in ({"logDigest": "0" * 64},
                            {"evidenceFiles": {"logDigest": "../outside.log"}},
                            {"evidenceFiles": {}}, {"logDigest": None}):
                self.assertEqual(verify_run_evidence([{**run, **changes}], root)["status"], "BLOCKED")
