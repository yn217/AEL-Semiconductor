"""Request IDs are unique across action and reassessment submissions."""
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gap_journal import GapJournal
from gap_review import GapConflict, GapState


class GapRequestIdentityTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.journal = GapJournal(Path(temp.name) / "journal.sqlite")
        self.initial = GapState("G", 1, "old", "P", ("target",), ("unit",))
        self.journal.initialize(self.initial)

    def action(self, identity, revision=1, digest="old", head=None):
        return dict(id=identity, gapRef="G", gapRevision=revision, gapDigest=digest,
                    profileId="P", previousActionId=head, action="confirm", reason="review",
                    relatedRefs=[], recheckSnapshotId=None, evaluationDigest=None)

    def submit(self, action):
        return self.journal.submit(action, verify_review=lambda *_a, **_k: True,
                                   references={}, snapshot_id="S", rechecks={}, basis={"approvable": True})

    def test_reassessment_cannot_reuse_action_id(self):
        state, _ = self.submit(self.action("A"))
        candidate = replace(self.initial, revision=2, digest="new")
        with self.assertRaises(GapConflict):
            self.journal.advance_version(candidate, expected_revision=1, expected_digest="old",
                                         expected_head="A", review_event={"id": "A", "gapId": "G"})
        self.assertEqual(self.journal.read("G"), state)

    def test_action_cannot_reuse_reassessment_id(self):
        state, _ = self.submit(self.action("A"))
        candidate = replace(self.initial, revision=2, digest="new")
        self.journal.advance_version(candidate, expected_revision=1, expected_digest="old",
                                     expected_head=state.head, review_event={"id": "B", "gapId": "G"})
        with self.assertRaises(GapConflict):
            self.submit(self.action("B", revision=2, digest="new"))
        self.assertEqual(self.journal.read("G"), candidate)
