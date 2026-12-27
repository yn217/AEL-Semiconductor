from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sael.analysis.change_session import prepare_session, verify_session


class ChangeSessionTest(unittest.TestCase):
    def test_pinned_explicit_inputs_and_expiry(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "target").write_text("before", encoding="utf8")
            (root / "evidence").write_text("source", encoding="utf8")
            descriptor = dict(id="S", baseCommit="C", snapshotId="snap", profileId="P", actorRef="actor",
                              policyVersion="v1", expiresAt="2030-01-01T00:00:00Z")
            now = datetime(2029, 1, 1, tzinfo=timezone.utc)
            session = prepare_session(root, descriptor, ["target"], ["evidence"], ["other"], now=now)
            current = {k: descriptor[k] for k in ("baseCommit", "snapshotId", "profileId", "policyVersion")}
            self.assertEqual(verify_session(session, root, current, now=now)["status"], "verified")
            self.assertEqual(verify_session(session, root, dict(current, profileId="other"), now=now)["status"], "stale")
            self.assertEqual(verify_session(session, root, current, now=datetime(2031, 1, 1, tzinfo=timezone.utc))["status"], "stale")
            (root / "evidence").write_text("changed", encoding="utf8")
            self.assertEqual(verify_session(session, root, current, now=now)["status"], "stale")
