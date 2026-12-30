import tests  # checkout bootstrap
import asyncio
import unittest

from external_integration import SyncSession, may_auto_follow, resolve_ids, resolve_selection


D = "sha256:" + "a" * 64
REF = dict(type="ExternalArtifactRef", toolId="diagram", artifactId="art", revisionDigest=D,
           profileId="P", kind="diagram")
MANIFEST = dict(type="CapabilityManifest", toolId="diagram", toolVersion="1", contractVersion="1",
                readCapabilities=["read"], writeCapabilities=[], limitations=[],
                selectionKinds=["instance", "port", "signal_slice", "time_range"],
                coordinateKinds=["localEdge", "absolute"])


def message(kind, payload, **changes):
    result = dict(type="SelectionMessage", messageId="m1", correlationToken="t1", originClientId="ext",
                  snapshotId="S", profileId="P", artifactRef=REF, selectionKind=kind,
                  selectionPayload=payload, cause="user")
    return dict(result, **changes)


def session(**kwargs):
    s = SyncSession("S", "P", D, MANIFEST, **kwargs)
    s.follow = s.mapping_approved = True
    return s


class SelectionScope(unittest.TestCase):
    def test_port_uses_hierarchy_and_element(self):
        s = session()
        msg = message("port", dict(pathSegments=["top", "u"], elementId="clk"))
        result = s.on_message(msg, {"top/u": "wrong", "top/u/clk": "right"})
        self.assertEqual(result["candidates"], ["right"])
        self.assertEqual(s.overlay["target"], "right")

    def test_time_requires_signal_and_matching_domain(self):
        msg = message("time_range", dict(elementId="q", coordinate=dict(
            kind="localEdge", domainRef="clkA", startEdge=2, endEdge=4)))
        self.assertEqual(session(active_domain="clkA").on_message(msg, {})["state"], "missing")
        self.assertEqual(session(active_domain="clkB").on_message(msg, {"q": "Q"})["state"], "unsupported")
        s = session(active_domain="clkA")
        self.assertEqual(s.on_message(msg, {"q": "Q"})["state"], "resolved")
        self.assertEqual(s.overlay["target"], dict(signalId="Q", coordinate=msg["selectionPayload"]["coordinate"]))

    def test_ambiguous_choice_expires_and_keeps_time_coordinate(self):
        msg = message("time_range", dict(elementId="q", coordinate=dict(
            kind="absolute", unit="ns", start=2, end=3)))
        s = session(time_unit="ps")
        self.assertEqual(s.on_message(msg, {"q": ["A", "B"]})["state"], "ambiguous")
        self.assertEqual(s.choose_candidate("B")["target"], dict(signalId="B", coordinate=dict(
            kind="absolute", unit="ps", start=2000, end=3000)))
        s.on_message(dict(msg, messageId="m2"), {"q": ["A", "B"]})
        s.digest = "new"
        with self.assertRaises(ValueError):
            s.choose_candidate("A")
        s.digest = D
        s.disconnect()
        s.reconnect()
        with self.assertRaises(ValueError):
            s.choose_candidate("A")

    def test_untrusted_identity_and_bad_mapping_do_not_follow(self):
        s = session()
        msg = message("instance", dict(pathSegments=["top", "u"]))
        bad = dict(msg, artifactRef=dict(REF, toolId="other"))
        self.assertNotEqual(s.on_message(bad, {"top/u": "A"})["state"], "resolved")
        self.assertIsNone(s.overlay)
        self.assertFalse(may_auto_follow(True, None, None, {}, None, None, None, True))
        self.assertFalse(may_auto_follow(True, "S", "P", REF, "S", "P", D, "yes"))
        self.assertEqual(resolve_ids(REF, "S", "P", D, {"x": "ABC"}, "x")["candidates"], ["ABC"])
        self.assertEqual(resolve_ids(REF, "S", "P", D, {"x": [None]}, "x")["state"], "missing")

    def test_echo_mismatch_does_not_consume_valid_response(self):
        s = session()
        s.request_selection("t1")
        msg = message("instance", dict(pathSegments=["top", "u"]), cause="programmatic")
        self.assertEqual(s.on_message(dict(msg, snapshotId="old"), {"top/u": "A"})["state"], "stale")
        self.assertEqual(s.on_message(dict(msg, messageId="m2"), {"top/u": "A"})["state"], "resolved")

    def test_write_capability_and_truthy_follow_are_rejected(self):
        msg = message("instance", dict(pathSegments=["top", "u"]))
        current = dict(snapshotId="S", profileId="P", artifactDigest=D, mappingApproved=True)
        bad = dict(MANIFEST, writeCapabilities=["canonical"])
        self.assertEqual(resolve_selection(msg, current, bad, {"top/u": "A"}, True)["status"], "unsupported")
        self.assertFalse(resolve_selection(msg, current, MANIFEST, {"top/u": "A"}, "yes")["autoReveal"])


class ConcurrentSelection(unittest.IsolatedAsyncioTestCase):
    async def test_newer_request_discards_old_reply(self):
        started, release = asyncio.Event(), asyncio.Event()

        class Transport:
            async def get_capability(self):
                return MANIFEST

            async def get_artifact(self, ref):
                return ref

            async def request_selection(self, msg, target):
                if msg["correlationToken"] == "t1":
                    started.set()
                    await release.wait()
                return dict(msg, messageId="reply-" + msg["correlationToken"], cause="programmatic")

        s = session()
        first = message("instance", dict(pathSegments=["top", "a"]))
        second = message("instance", dict(pathSegments=["top", "b"]), messageId="m2", correlationToken="t2")
        pending = asyncio.create_task(s.synchronize(Transport(), first, {"top/a": "A"}))
        await started.wait()
        current = await s.synchronize(Transport(), second, {"top/b": "B"})
        release.set()
        old = await pending
        self.assertEqual(current["overlay"]["target"], "B")
        self.assertEqual(old["state"], "discarded")
        self.assertEqual(s.overlay["target"], "B")
