import hashlib
from pathlib import Path
import tempfile
import unittest

from tools.gui_quality_report import report
from sael.core import gui_acceptance_gate as gate


class GuiReportEvidenceTest(unittest.TestCase):
    def test_report_forwards_evidence_root_to_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            content = b"execution evidence"
            (Path(directory) / "run.log").write_bytes(content)
            baseline = dict(commitSha="a" * 40, specRevision="r1", fixtureDigest="b" * 64)
            obligation = {**{k: "x" for k in gate.OBLIGATION_FIELDS},
                          "obligationId": "O1", "severity": "critical", "specRevision": "r1"}
            run = {**{k: "x" for k in gate.MANIFEST_FIELDS}, **baseline, "seed": 0,
                   "result": "PASS", "obligationIds": ["O1"],
                   "logDigest": hashlib.sha256(content).hexdigest(),
                   "evidenceFiles": {"logDigest": "run.log"}}
            data = dict(commitSha=baseline["commitSha"], obligations=[obligation], runs=[run],
                        guiGateBaseline=baseline,
                        guiGatePolicy={g: dict(dependsOn=[], obligationIds=["O1"]) for g in gate.GUI_GATES})
            result = report(data, directory)
            self.assertNotIn("EVIDENCE_FILES_UNVERIFIED", result["guiGates"]["gates"]["G1"]["reasons"])
            (Path(directory) / "run.log").write_bytes(b"changed")
            result = report(data, directory)
            self.assertIn("EVIDENCE_FILES_UNVERIFIED", result["guiGates"]["gates"]["G1"]["reasons"])
