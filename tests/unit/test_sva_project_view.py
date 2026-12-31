import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.verification.sva_project_view import attach


class SvaProjectViewTest(unittest.TestCase):
    def test_pinned_instance_evidence_and_stale_file(self):
        span = dict(startLine=1, startColumn=1, endLine=1, endColumn=20)
        page = dict(items=[dict(kind="assert", span=span)])
        entry = dict(artifactId="RTL", span=span, toolSemanticsRef="tool-v1", instance=dict(instanceRef="I1", kind="assert", profileId="P"),
                     summary=dict(runId="R1", toolSemanticsRef="tool-v1", assertionInstanceRef="I1", snapshotId="S", profileId="P", attemptCount=1,
                                  nonvacuousPassCount=1, vacuousCount=0, failCount=0, disabledCount=0, pendingCount=0))
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "analysis/sva-attempts.json"
            path.parent.mkdir()
            semantics = dict(ref='tool-v1', tool='sim', toolVersion='1', counting=dict(
                vacuousCount='excluded_from_attemptCount', disabledCount='included_in_attemptCount',
                pendingCount='unspecified'))
            data = dict(snapshotId="S", profileId="P", toolSemantics={'tool-v1': semantics}, instances=[entry], checkpoints=[dict(
                id="CP", assertionRefs=["I1"], needs=dict(antecedent=True, observation=True, completion=True),
                remainingObligations=["REQ-OTHER"])])
            path.write_text(json.dumps(data), encoding="utf-8")
            result = attach(page, root, "RTL", "S", "P")["items"][0]["assertionResults"][0]
            self.assertEqual(result["status"], "nonvacuous_pass")
            self.assertEqual((result["runId"], result["toolSemanticsRef"]), ("R1", "tool-v1"))
            checkpoint = attach(page, root, "RTL", "S", "P")["items"][0]["checkpointResults"][0]
            self.assertEqual((checkpoint["status"], checkpoint["autoPass"]), ("partial", False))
            self.assertNotIn("assertionResults", attach(page, root, "RTL", "old", "P")["items"][0])
            self.assertEqual(attach(page, root, "OTHER", "S", "P")["items"][0]["assertionResults"], [])
            entry["summary"]["snapshotId"] = "old"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(attach(page, root, "RTL", "S", "P")["items"][0]["assertionResults"][0]["status"], "unknown")
            del entry["summary"]["runId"]
            entry["summary"]["snapshotId"] = "S"
            path.write_text(json.dumps(data), encoding="utf-8")
            result = attach(page, root, "RTL", "S", "P")["items"][0]["assertionResults"][0]
            self.assertEqual((result["status"], result["reason"]), ("unknown", "execution_provenance_missing"))
            entry['summary']['runId'] = 'R1'
            del data['toolSemantics']['tool-v1']
            path.write_text(json.dumps(data), encoding='utf-8')
            result = attach(page, root, 'RTL', 'S', 'P')['items'][0]['assertionResults'][0]
            self.assertEqual(result['reason'], 'tool_semantics_unresolved')
