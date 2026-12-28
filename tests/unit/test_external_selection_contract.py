import unittest

from sael.integration.external_integration import negotiate_selection, resolve_selection


def fixture(kind, payload):
    ref = dict(type="ExternalArtifactRef", toolId="viewer", artifactId="a",
               revisionDigest="sha256:" + "a" * 64, profileId="P", kind="diagram")
    manifest = dict(type="CapabilityManifest", toolId="viewer", toolVersion="1", contractVersion="1",
                    readCapabilities=["read"], selectionKinds=[kind], coordinateKinds=["localEdge"],
                    writeCapabilities=[], limitations=[])
    message = dict(type="SelectionMessage", messageId="m", correlationToken="t", originClientId="c",
                   snapshotId="S", profileId="P", artifactRef=ref, selectionKind=kind,
                   selectionPayload=payload, cause="user")
    current = dict(snapshotId="S", profileId="P", artifactDigest=ref["revisionDigest"],
                   contractVersion="1", activeDomain="clk", timeUnit="ps")
    return manifest, message, current


class SelectionContractTests(unittest.TestCase):
    def test_port_identity_and_version(self):
        cap, msg, current = fixture("port", dict(pathSegments=["top", "u"], elementId="clk"))
        result = resolve_selection(msg, current, cap, {"top/u/clk": ["local"]})
        self.assertEqual(result["candidates"], ["local"])
        self.assertEqual(resolve_selection(msg, current, cap, {"top/u": ["wrong"]})["status"], "missing")
        msg["artifactRef"]["toolId"] = "other"
        self.assertEqual(negotiate_selection(cap, msg, current)["status"], "stale")

    def test_typed_range_preserves_endpoints(self):
        cap, msg, current = fixture("time_range", dict(elementId="q", coordinate=dict(
            kind="localEdge", domainRef="clk", startEdge=2, endEdge=5)))
        result = resolve_selection(msg, current, cap, {"q": "local-q"})
        self.assertEqual(result["candidates"][0]["endEdge"], 5)
        self.assertEqual(result["signalTarget"], "local-q")
        self.assertEqual(resolve_selection(msg, current, cap, {})["status"], "missing")
        cap["coordinateKinds"] = []
        self.assertEqual(resolve_selection(msg, current, cap, {})["status"], "unsupported")
