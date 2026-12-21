"""#62 / PRD-011 (AT-009/024/027): the spec, the RTL and the verification code are each revised on their own in a real project that
holds an approved link review. For every revision the impacted IDs, the review-needed state of the old approval and the approval
history have to agree: only the changed file is reported as changed, the links that depend on it are listed for review, an approval
whose evidence moved is no longer current (and cannot be re-approved on the spot), an unrelated approval is left alone, and the
old approval record itself is never rewritten."""
import hashlib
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

TARGET = "TR-RTL-003-B"          # REQ-FIFO-003-B implemented_by ART-RTL, anchored in the spec and the RTL


# Note: the review is stale after ANY change to a file its anchors rest on (the design is file-hash based and conservative), so
# these edits prove "an evidenced file moved", not that the anchored text itself was hit.
def edit_spec(text):
    return text.replace("Full", "Fully", 1)


def edit_source(text):
    return "// revised\n" + text


CASES = (
    ("spec", "ART-SPEC", "specs/fifo.md", edit_spec, "stale"),
    ("rtl", "ART-RTL", "rtl/sync_fifo.sv", edit_source, "stale"),
    ("verification", "ART-SVA", "verif/fifo_sva.sv", edit_source, "approved"),   # TR-RTL-003-B does not rest on the SVA
)


class ThreeKindChangeImpact(unittest.TestCase):
    def approved_project(self, directory):
        project = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(directory) / "p", ignore=shutil.ignore_patterns(".sael-cache"))
        base = model_loader.load(project)
        state = reviews.describe(base, base.records[TARGET])
        review_id = reviews.write(project, base, "/api/v1/reviews", dict(
            profileId=base.profile, expectedSnapshotId=base.snapshot_id, targetId=TARGET, targetDigest=state["targetDigest"],
            decision="approved", reason="Check both guard and pointer update"))
        base = model_loader.load(project)
        self.assertEqual(reviews.describe(base, base.records[TARGET])["reviewState"], "approved")
        return project, base, review_id

    def test_each_revision_reports_its_own_impact_and_keeps_the_approval_history_consistent(self):
        for label, artifact, relative, edit, expected_state in CASES:
            with self.subTest(change=label), tempfile.TemporaryDirectory() as directory:
                project, base, review_id = self.approved_project(directory)
                review_file = next((project / ".sael" / "reviews").glob("*.json"))
                review_bytes = review_file.read_bytes()
                path = project / relative
                path.write_text(edit(path.read_text(encoding="utf-8")), encoding="utf-8")
                current = model_loader.load(project, previous=base)
                rows = change_impact.compare(base, current)
                by_id = {row["id"]: row for row in rows}
                changed = sorted(row["id"] for row in rows if row["change"] == "source_changed")
                self.assertEqual(changed, [artifact])                                         # only the edited file changed
                self.assertTrue(any(row["kind"] == "Trace" for row in rows))
                sva_links = [key for key, record in base.records.items() if record["kind"] == "Trace" and record["to"]["id"] == "ART-SVA"]
                if label == "verification":
                    self.assertTrue(sva_links)
                    self.assertTrue(set(sva_links) <= set(by_id), "links to the revised verification file are not listed for review")
                    self.assertTrue(any(row["kind"] == "VerificationPattern" for row in rows))
                if label in ("spec", "rtl"):
                    self.assertIn(TARGET, by_id)                                              # the approved link itself is listed
                    self.assertEqual(by_id[TARGET]["change"], "review_candidate")
                state = reviews.describe(current, current.records[TARGET])
                self.assertEqual(state["reviewState"], expected_state)
                self.assertEqual(state["canApprove"], expected_state != "stale")              # stale evidence cannot simply be re-approved
                self.assertEqual(review_file.read_bytes(), review_bytes)                      # the old approval is history, never rewritten
                self.assertEqual([r["id"] for r in current.by_kind["Review"]], [r["id"] for r in base.by_kind["Review"]])
                self.assertEqual(current.records[review_id]["decision"], "approved")
                self.assertEqual(hashlib.sha256(review_file.read_bytes()).hexdigest(), hashlib.sha256(review_bytes).hexdigest())

    def test_the_three_revisions_do_not_leak_into_each_other(self):
        impacted = {}
        for label, artifact, relative, edit, _state in CASES:
            with tempfile.TemporaryDirectory() as directory:
                project, base, _ = self.approved_project(directory)
                path = project / relative
                path.write_text(edit(path.read_text(encoding="utf-8")), encoding="utf-8")
                impacted[label] = {row["id"] for row in change_impact.compare(base, model_loader.load(project, previous=base))}
        self.assertNotEqual(impacted["spec"], impacted["rtl"])
        self.assertNotEqual(impacted["rtl"], impacted["verification"])
        self.assertNotEqual(impacted["spec"], impacted["verification"])
        for label, artifact, *_ in CASES:
            self.assertIn(artifact, impacted[label])


if __name__ == "__main__":
    unittest.main()
