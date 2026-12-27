"""#53 / PRD-002: register and revise a requirement and compare the previous and current ID, scope, owner and status; a revision
keeps the ID and the old approval as history but no longer current, broken references are reported as blocking on load, and the registration path refuses an unknown parent (duplicate IDs: test_model)."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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
        review_file, = (self.root / ".sael" / "reviews").glob(review_id + "*.json")
        before_bytes = review_file.read_bytes()
        self.edit(revision=2, owner="new-owner", lifecycle="reviewed",
                  applicability={"profiles": ["default"], "condition": "WIDTH=64 only"})
        current = model_loader.load(self.root, previous=base)
        self.assertIn(REQ, current.records, current.diagnostics[:6])
        new = current.records[REQ]
        self.assertFalse(current.fatal, current.diagnostics)
        self.assertEqual(old["id"], new["id"])
        self.assertEqual((old["revision"], new["revision"]), (1, 2))
        self.assertEqual((old["owner"], new["owner"]), ("fixture", "new-owner"))
        self.assertEqual((old["lifecycle"], new["lifecycle"]), ("draft", "reviewed"))
        self.assertEqual((old["applicability"]["condition"], new["applicability"]["condition"]),
                         ("default WIDTH=32 DEPTH=8", "WIDTH=64 only"))
        self.assertNotEqual(base.record_digests[REQ], current.record_digests[REQ])
        row, = [r for r in change_impact.compare(base, current) if r["id"] == REQ]
        self.assertEqual(row["change"], "record_changed")
        self.assertEqual(reviews.describe(current, new)["reviewState"], "stale")
        self.assertEqual(review_file.read_bytes(), before_bytes)                             # history is kept unchanged
        self.assertIn(review_id, current.records)

    def test_broken_references_are_reported_as_blocking(self):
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
        restored = model_loader.load(self.root)
        self.assertFalse(any(d["ruleId"] == "REF-001" and d["entityId"] == REQ for d in restored.diagnostics))

    def test_a_missing_parent_cannot_be_approved(self):
        self.edit(parent="REQ-NOPE")
        model = model_loader.load(self.root)
        state = reviews.describe(model, model.records[REQ])
        self.assertFalse(state["canApprove"])
        with self.assertRaises(ValueError):
            reviews.write(self.root, model, "/api/v1/reviews", dict(
                profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=REQ,
                targetDigest=state["targetDigest"], decision="approved", reason="fixture"))

    def test_registering_with_an_unknown_parent_is_refused_and_writes_nothing(self):
        model = model_loader.load(self.root)
        artifact = model.records["ART-SPEC"]
        body = dict(expectedSnapshotId=model.snapshot_id, profileId=model.profile, artifactId="ART-SPEC",
                    contentHash=model.sources["ART-SPEC"].hash, span=dict(startLine=1, startColumn=1, endLine=1, endColumn=5),
                    id="REQ-NEW-001", title="New", statement="statement", scope="leaf", parent="REQ-NOPE",
                    condition="default", reason="fixture", acceptance=[dict(id="AC-01", condition="c", expected="e", timing="t",
                    observables=["o"], exceptions=["x"])])
        self.assertEqual(artifact["artifactKind"], "spec")
        files = sorted(p.name for p in (self.root / ".sael").rglob("*.json"))
        with self.assertRaisesRegex(ValueError, "Parent requirement not found"):
            reviews.write_manual_requirement(model, body)
        self.assertEqual(sorted(p.name for p in (self.root / ".sael").rglob("*.json")), files)
        reviews.write_manual_requirement(model_loader.load(self.root), dict(body, parent=None))   # the same request is accepted otherwise
        self.assertIn("REQ-NEW-001", model_loader.load(self.root).records)


if __name__ == "__main__":
    unittest.main()
