import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import audit_readiness_history as history


class HistoricalAuditTests(unittest.TestCase):
    def test_pinned_anchor_and_head_drift(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            overlay = {
                "baselineCommit": "base", "sourceBlobs": {"spec.md": "pin"},
                "obligations": [{"id": "candidate", "sources": [{
                    "path": "spec.md", "startLine": 1, "endLine": 1,
                    "excerptSha256": hashlib.sha256(b"original").hexdigest()
                }]}]
            }
            (root / "docs/readiness-detail-obligations.json").write_text(json.dumps(overlay), encoding="utf-8")

            def git(_, *args):
                if args[0] == "cat-file":
                    return b"original\n"
                return b"new" if args[1].startswith("HEAD:") else b"pin"

            with patch.object(history, "git", side_effect=git):
                report = history.audit(root)
                self.assertEqual(report["historicalStatus"], "PASS")
                self.assertEqual(report["headDrift"], ["spec.md"])
                overlay["obligations"][0]["sources"][0]["excerptSha256"] = "bad"
                (root / "docs/readiness-detail-obligations.json").write_text(json.dumps(overlay), encoding="utf-8")
                self.assertEqual(history.audit(root)["historicalStatus"], "FAIL")
