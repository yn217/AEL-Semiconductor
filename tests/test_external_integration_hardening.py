import unittest

from external_integration import SyncSession, resolve_selection


class ExternalHardening(unittest.TestCase):
    def test_echo_requires_follow_and_approved_mapping(self):
        session = SyncSession("S", "P", "D", {"selectionKinds": ["instance"]})
        session.request_selection("token")
        msg = dict(messageId="M", correlationToken="token", cause="programmatic", snapshotId="S",
                   profileId="P", artifactRef=dict(profileId="P", revisionDigest="D"),
                   selectionKind="instance", selectionPayload=dict(elementId="u"))
        self.assertTrue(session.on_message(msg, {"u": ["A"]}, request_epoch=0)["needsUserAction"])
        self.assertIsNone(session.overlay)
        with self.assertRaises(ValueError):
            session.choose_candidate("invented")

    def test_tool_identity_is_pinned(self):
        state = dict(snapshotId="S", profileId="P", artifactDigest="D")
        manifest = dict(toolId="expected", selectionKinds=["instance"])
        msg = dict(snapshotId="S", profileId="P",
                   artifactRef=dict(toolId="other", profileId="P", revisionDigest="D"),
                   selectionKind="instance", selectionPayload=dict(path=["top"]))
        self.assertEqual(resolve_selection(msg, state, manifest, {"top": "A"}, True)["status"], "stale")
