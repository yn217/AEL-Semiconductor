import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from model_loader import check_external_candidate

DIGEST = "sha256:" + "a" * 64
REF = {"type": "ExternalArtifactRef", "toolId": "diagram", "artifactId": "art1",
       "revisionDigest": DIGEST, "profileId": "p1", "kind": "diagram"}
MANIFEST = {"type": "CapabilityManifest", "toolId": "diagram", "toolVersion": "1.0", "contractVersion": "0.24",
            "readCapabilities": ["read"], "selectionKinds": ["instance"], "coordinateKinds": ["localEdge"],
            "writeCapabilities": [], "limitations": ["no wires"]}
PAYLOADS = {
    "instance": {"pathSegments": ["top", "u0"]},
    "port": {"pathSegments": ["top"], "elementId": "clk"},
    "net": {"pathSegments": ["top"], "elementId": "n1"},
    "signal_slice": {"pathSegments": ["top"], "elementId": "data", "bitRange": {"msb": 7, "lsb": 0}, "domainRef": "clk_a"},
    "time_range": {"elementId": "data", "coordinate": {"kind": "localEdge", "domainRef": "clk_a", "startEdge": 1, "endEdge": 4}},
    "diagram_element": {"elementId": "e1"},
}


def message(kind="instance", payload=None):
    return {"type": "SelectionMessage", "messageId": "m1", "correlationToken": "t1", "originClientId": "c1",
            "snapshotId": "s1", "profileId": "p1", "artifactRef": dict(REF), "selectionKind": kind,
            "selectionPayload": copy.deepcopy(PAYLOADS[kind] if payload is None else payload), "cause": "user"}


class ExternalIntegrationModelTest(unittest.TestCase):
    def status(self, obj, **kw):
        return check_external_candidate(obj, **kw)["status"]

    def test_valid_shapes(self):
        self.assertEqual(self.status(MANIFEST), "valid")
        self.assertEqual(self.status(REF), "valid")
        self.assertEqual(self.status(dict(REF, sourceMapDigest=DIGEST)), "valid")
        for kind in PAYLOADS:
            self.assertEqual(self.status(message(kind)), "valid", kind)
        absolute = {"elementId": "d", "coordinate": {"kind": "absolute", "unit": "ns", "start": 0, "end": 10}}
        self.assertEqual(self.status(message("time_range", absolute)), "valid")
        origin = dict(message(), originPaneId="left")
        self.assertEqual(self.status(origin, snapshot_id="s1", profile_id="p1"), "valid")

    def test_unknown_kind_is_unsupported(self):
        result = check_external_candidate(message("instance") | {"selectionKind": "bus", "selectionPayload": {"x": 1}})
        self.assertEqual(result["status"], "unsupported")
        broken = message("instance") | {"selectionKind": "bus"}
        del broken["messageId"]
        self.assertEqual(self.status(broken), "invalid")

    def test_missing_and_extra_fields(self):
        for key in ("correlationToken", "originClientId", "snapshotId", "artifactRef", "cause"):
            bad = message()
            del bad[key]
            self.assertEqual(self.status(bad), "invalid", key)
        for key in ("revisionDigest", "profileId", "kind"):
            bad = dict(REF)
            del bad[key]
            self.assertEqual(self.status(bad), "invalid", key)
        for key in ("limitations", "writeCapabilities", "coordinateKinds"):
            bad = dict(MANIFEST)
            del bad[key]
            self.assertEqual(self.status(bad), "invalid", key)
        self.assertEqual(self.status(dict(REF, extra=1)), "invalid")
        self.assertEqual(self.status([]), "invalid")
        self.assertEqual(self.status({"type": "Other"}), "invalid")

    def test_payload_boundaries(self):
        cases = [
            ("instance", {"pathSegments": []}),
            ("instance", {"pathSegments": [""]}),
            ("port", {"pathSegments": ["top"]}),
            ("diagram_element", {}),
            ("signal_slice", dict(PAYLOADS["signal_slice"], bitRange={"msb": 0, "lsb": 7})),
            ("signal_slice", dict(PAYLOADS["signal_slice"], bitRange={"msb": -1, "lsb": -1})),
            ("signal_slice", {k: v for k, v in PAYLOADS["signal_slice"].items() if k != "domainRef"}),
            ("time_range", {"elementId": "d", "coordinate": {"kind": "absolute", "start": 0, "end": 1}}),
            ("time_range", {"elementId": "d", "coordinate": {"kind": "localEdge", "startEdge": 0, "endEdge": 1}}),
            ("time_range", {"elementId": "d", "coordinate": {"kind": "localEdge", "domainRef": "c", "startEdge": 5, "endEdge": 1}}),
            ("time_range", {"elementId": "d", "coordinate": {"kind": "absolute", "unit": "ns", "start": 9, "end": 1}}),
        ]
        for kind, payload in cases:
            self.assertEqual(self.status(message(kind, payload)), "invalid", (kind, payload))
        one_bit = dict(PAYLOADS["signal_slice"], bitRange={"msb": 3, "lsb": 3})
        self.assertEqual(self.status(message("signal_slice", one_bit)), "valid")

    def test_snapshot_and_profile_mismatch(self):
        self.assertEqual(self.status(message(), snapshot_id="s2"), "invalid")
        self.assertEqual(self.status(message(), profile_id="p2"), "invalid")
        bad = message()
        bad["artifactRef"]["profileId"] = "p2"
        self.assertEqual(self.status(bad), "invalid")

    def test_digest_and_ids(self):
        self.assertEqual(self.status(dict(REF, revisionDigest="abc")), "invalid")
        self.assertEqual(self.status(dict(REF, sourceMapDigest="zz")), "invalid")
        self.assertEqual(self.status(dict(REF, artifactId="")), "invalid")
        self.assertEqual(self.status(dict(MANIFEST, selectionKinds=["a", "a"])), "invalid")


if __name__ == "__main__":
    unittest.main()
