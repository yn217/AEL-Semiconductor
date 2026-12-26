import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.gui_evidence_verify import verify_run_evidence


class GuiEvidenceTest(unittest.TestCase):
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
