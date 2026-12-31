"""docs/95 §8.2 (#543): exercise the sync sequence without an external tool."""
import tests  # checkout bootstrap
import asyncio
import unittest

from external_integration import SyncSession


CAP = dict(toolId="diagram", toolVersion="1", contractVersion="1", selectionKinds=["instance"])
REF = dict(toolId="diagram", artifactId="drawing", profileId="P", revisionDigest="D")
MSG = dict(messageId="M", correlationToken="T", cause="user", snapshotId="S", profileId="P",
           artifactRef=REF, selectionKind="instance", selectionPayload=dict(path=["top", "u"]))


class Transport:
    def __init__(self, session):
        self.session = session
        self.calls = []
        self.artifact = REF
        self.change_on_reply = False
        self.offline = False
        self.wrong_token = False

    async def get_capability(self):
        self.calls.append("capability")
        await asyncio.sleep(0)
        if self.offline:
            raise ConnectionError("disconnected")
        return CAP

    async def get_artifact(self, ref):
        self.calls.append("artifact")
        return self.artifact

    async def request_selection(self, message, target):
        self.calls.append(("selection", target))
        if self.change_on_reply:
            self.session.local_selection_changed()
        return dict(message, messageId="reply", cause="programmatic",
                    correlationToken="wrong" if self.wrong_token else message["correlationToken"])


class SyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = SyncSession("S", "P", "D")
        self.session.follow = True
        self.session.mapping_approved = True
        self.transport = Transport(self.session)

    async def test_order_and_single_overlay(self):
        result = await self.session.synchronize(self.transport, MSG, {"top/u": ["local-u"]})
        self.assertEqual(self.transport.calls, ["capability", "artifact", ("selection", "local-u")])
        self.assertEqual(result["overlay"]["target"], "local-u")
        self.assertFalse(result["fire"])
        again = await self.session.synchronize(self.transport, MSG, {"top/u": ["local-u"]})
        self.assertEqual(again["state"], "ignored")
        self.assertEqual(len(self.transport.calls), 3)

    async def test_stale_and_ambiguous_never_request(self):
        self.transport.artifact = dict(REF, revisionDigest="old")
        result = await self.session.synchronize(self.transport, MSG, {"top/u": ["A"]})
        self.assertEqual(result["state"], "stale")
        self.transport.artifact = REF
        result = await self.session.synchronize(self.transport, MSG, {"top/u": ["A", "B"]})
        self.assertEqual((result["state"], result["candidates"]), ("ambiguous", ["A", "B"]))
        self.assertEqual(self.session.choose_candidate("B")["target"], "B")
        self.assertNotIn(("selection", "A"), self.transport.calls)

    async def test_follow_and_approval_required(self):
        for follow, approved in ((False, True), (True, False)):
            self.session.follow, self.session.mapping_approved = follow, approved
            result = await self.session.synchronize(self.transport, MSG, {"top/u": ["A"]})
            self.assertTrue(result["needsUserAction"])
            self.assertIsNone(self.session.overlay)
        self.assertNotIn(("selection", "A"), self.transport.calls)

    async def test_changed_selection_and_mismatched_reply_are_discarded(self):
        self.transport.change_on_reply = True
        result = await self.session.synchronize(self.transport, MSG, {"top/u": ["A"]})
        self.assertEqual(result["state"], "discarded")
        self.assertIsNone(self.session.overlay)
        self.transport.change_on_reply = False
        self.transport.wrong_token = True
        result = await self.session.synchronize(self.transport, dict(MSG, correlationToken="T2"), {"top/u": ["A"]})
        self.assertEqual(result["state"], "stale")
        self.assertIsNone(self.session.overlay)

    async def test_offline_preserves_viewer_and_overlay(self):
        self.session.overlay = dict(target="existing")
        self.transport.offline = True
        result = await self.session.synchronize(self.transport, MSG, {})
        self.assertEqual(result["state"], "offline")
        self.assertEqual(result["overlay"], dict(target="existing"))
        self.assertTrue(self.session.status()["viewerUsable"])

    async def test_reconnect_discards_response_from_previous_connection(self):
        session = self.session
        class ReconnectingTransport(Transport):
            async def request_selection(self, message, target):
                session.disconnect()
                session.reconnect()
                return await super().request_selection(message, target)

        session.overlay = dict(target="existing")
        result = await session.synchronize(ReconnectingTransport(session), MSG, {"top/u": ["A"]})
        self.assertEqual(result["state"], "discarded")
        self.assertEqual(session.overlay, dict(target="existing"))

    async def test_echo_and_unmapped_path_do_not_fire(self):
        result = await self.session.synchronize(self.transport, dict(MSG, cause="programmatic"), {})
        self.assertEqual(result["state"], "ignored")
        result = await self.session.synchronize(self.transport, MSG, {"u": ["wrong-instance"]})
        self.assertEqual(result["state"], "missing")

    async def test_concurrent_requests_share_no_correlation_token(self):
        results = await asyncio.gather(*(self.session.synchronize(self.transport, MSG, {"top/u": ["A"]})
                                         for _ in range(2)))
        self.assertEqual(sum(call == ("selection", "A") for call in self.transport.calls), 1)
        self.assertIn("ignored", [result["state"] for result in results])

    def test_reply_cannot_override_recorded_epoch(self):
        self.session.manifest = CAP
        self.session.request_selection("T")
        epoch = self.session.local_selection_changed()
        result = self.session.on_message(dict(MSG, cause="programmatic"), {"top/u": ["A"]}, request_epoch=epoch)
        self.assertEqual(result["state"], "discarded")


if __name__ == "__main__":
    unittest.main()
