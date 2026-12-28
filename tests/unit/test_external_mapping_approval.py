import asyncio
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.integration import external_integration as external

REF = dict(type="ExternalArtifactRef", toolId="tool", artifactId="drawing",
           revisionDigest="sha256:" + "a" * 64, profileId="P", kind="diagram")
CAP = dict(type="CapabilityManifest", toolId="tool", toolVersion="1", contractVersion="1",
           readCapabilities=["read"], selectionKinds=["signal_slice"], coordinateKinds=[],
           writeCapabilities=[], limitations=[])
MSG = dict(type="SelectionMessage", messageId="m", correlationToken="t", originClientId="client",
           snapshotId="S", profileId="P", artifactRef=REF, selectionKind="signal_slice", cause="user",
           selectionPayload=dict(pathSegments=["top", "u"], elementId="data",
                                 bitRange=dict(msb=7, lsb=4), domainRef="clk"))
MAP = {"top/u/data": [dict(targetId="signal", bitRange=dict(msb=15, lsb=0), domainRef="clk")]}
CTX = dict(snapshotId="S", profileId="P", artifactDigest=REF["revisionDigest"], mappingApproved=True)


class MappingApprovalTest(unittest.TestCase):
    def test_approval_binds_mapping_artifact_and_capability(self):
        context = dict(CTX, mappingApproval=external.mapping_approval("S", "P", REF, MAP, CAP))
        self.assertFalse(external.resolve_selection(MSG, CTX, CAP, MAP, True)["autoReveal"])
        self.assertTrue(external.resolve_selection(MSG, context, CAP, MAP, True)["autoReveal"])
        self.assertFalse(external.resolve_selection(MSG, context, dict(CAP, toolVersion="2"), MAP, True)["autoReveal"])
        changed = {"top/u/data": [dict(MAP["top/u/data"][0], targetId="other")]}
        self.assertFalse(external.resolve_selection(MSG, context, CAP, changed, True)["autoReveal"])
        self.assertFalse(external.resolve_selection(MSG, dict(context, snapshotId="new"),
                                                    CAP, MAP, True)["autoReveal"])

    def test_slice_requires_domain_and_range_evidence(self):
        for entry in ("signal", dict(targetId="signal", bitRange=dict(msb=3, lsb=0), domainRef="clk"),
                      dict(targetId="signal", bitRange=dict(msb=15, lsb=0), domainRef="other")):
            result = external.resolve_selection(MSG, CTX, CAP, {"top/u/data": [entry]}, True)
            self.assertEqual(result["status"], "missing")
            self.assertFalse(result["autoReveal"])
        result = external.resolve_selection(MSG, CTX, CAP, MAP)
        self.assertEqual(result["candidates"], ["signal"])

    def test_session_rejects_changed_mapping_after_approval(self):
        session = external.SyncSession("S", "P", REF["revisionDigest"], CAP)
        session.follow = True
        session.approve_mapping(REF, MAP, CAP)
        changed = {"top/u/data": [dict(MAP["top/u/data"][0], targetId="other")]}
        result = session.on_message(MSG, changed)
        self.assertTrue(result["needsUserAction"])
        self.assertIsNone(session.overlay)
        result = session.on_message(dict(MSG, messageId="m2", correlationToken="t2"), MAP)
        self.assertEqual(result["overlay"]["target"], "signal")
