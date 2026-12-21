"""#53 / PRD-002: register and revise a requirement and compare the previous and current ID, scope, owner and status; a revision
keeps the ID and the old approval as history but no longer current, and duplicate IDs or broken references are not registered."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import change_impact
import model_loader
import reviews

REQ = "REQ-FIFO-002"


class RequirementIdentity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(temp.name) / "p", ignore=shutil.ignore_patterns(".sael-cache"))
        self.path = self.root / ".sael" / "requirements" / (REQ + ".json")

    def edit(self, **changes):
        record = json.loads(self.path.read_text(encoding="utf-8"))
        record.update(changes)
        self.path.write_text(json.dumps(record, ensure_ascii=False), "utf8")

    def test_a_revision_keeps_the_id_and_the_old_approval_is_no_longer_current(self):
        base = model_loader.load(self.root)
        old = dict(base.records[REQ])
        state = reviews.describe(base, base.records[REQ])
        review_id = reviews.write(self.root, base, "/api/v1/reviews", dict(
            profileId=base.profile, expectedSnapshotId=base.snapshot_id, targetId=REQ,
            targetDigest=state["targetDigest"], decision="approved", reason="fixture"))
        base = model_loader.load(self.root)
        self.assertEqual(reviews.describe(base, base.records[REQ])["reviewState"], "approved")
        review_file = next((self.root / ".sael" / "reviews").glob("*.json"))
        before_bytes = review_file.read_bytes()
        self.edit(revision=2, owner="new-owner", lifecycle="reviewed",
                  applicability={"profiles": ["default"], "condition": "WIDTH=64 only"})
        current = model_loader.load(self.root, previous=base)
        self.assertIn(REQ, current.records, current.diagnostics[:6])
        new = current.records[REQ]
        self.assertFalse(current.fatal, current.diagnostics)
        self.assertEqual((old["id"], new["id"]), (REQ, REQ))
        self.assertEqual((old["revision"], new["revision"]), (1, 2))
        self.assertEqual((old["owner"], new["owner"]), ("fixture", "new-owner"))
        self.assertEqual((old["lifecycle"], new["lifecycle"]), ("draft", "reviewed"))
        self.assertEqual(new["applicability"]["condition"], "WIDTH=64 only")
        self.assertNotEqual(base.record_digests[REQ], current.record_digests[REQ])
        row, = [r for r in change_impact.compare(base, current) if r["id"] == REQ]
        self.assertEqual(row["change"], "record_changed")
        self.assertNotEqual(reviews.describe(current, new)["reviewState"], "approved")
        self.assertEqual(review_file.read_bytes(), before_bytes)                             # history is kept unchanged
        self.assertIn(review_id, current.records)

    def test_broken_references_are_refused_as_a_whole(self):
        original = self.path.read_bytes()
        for label, changes in (("source anchor", dict(sourceAnchors=["ANC-NOPE"])),
                               ("parent", dict(parent="REQ-NOPE"))):
            with self.subTest(broken=label):
                self.path.write_bytes(original)
                self.edit(**changes)
                model = model_loader.load(self.root)
                self.assertTrue(any(d["ruleId"] == "REF-001" and d["entityId"] == REQ and d["blocking"] for d in model.diagnostics),
                                [(d["ruleId"], d["entityId"]) for d in model.diagnostics])
        self.path.write_bytes(original)
        self.assertFalse(model_loader.load(self.root).fatal)


if __name__ == "__main__":
    unittest.main()
