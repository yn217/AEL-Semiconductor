"""A resolved anchor must not keep a trace approved after its source changes."""
import shutil
import tempfile
import unittest
import json
from pathlib import Path

import model_loader
import reviews


class TraceReviewSourceVersionTest(unittest.TestCase):
    def test_trace_metadata_changes_are_visible_in_review_diff(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / 'fifo'
            shutil.copytree(root / 'examples/sync_fifo', project)
            model = model_loader.load(project)
            target = 'TR-RTL-006'
            reviews.write(project, model, '/api/v1/reviews', dict(
                expectedSnapshotId=model.snapshot_id, profileId=model.profile, targetId=target,
                targetDigest=model.target_digest(target), decision='approved', reason='Reviewed'))
            path = project / '.sael/traces' / (target + '.json')
            trace = json.loads(path.read_text(encoding='utf8'))
            old = trace['title']
            trace['title'] = 'Updated trace title'
            path.write_text(json.dumps(trace), encoding='utf8')
            changed = model_loader.load(project)
            state = reviews.describe(changed, changed.records[target])
            self.assertEqual(state['reviewState'], 'stale')
            self.assertEqual(state['reviewChanges']['fields']['title'],
                             dict(previous=old, current=trace['title']))

    def test_requirement_and_legacy_reviews_cannot_survive_source_change(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "fifo"
            shutil.copytree(root / "examples/sync_fifo", project)
            model = model_loader.load(project)
            target = "REQ-FIFO-003-A"
            description = reviews.describe(model, model.records[target])
            rid = reviews.write(project, model, "/api/v1/reviews", dict(
                expectedSnapshotId=model.snapshot_id, profileId=model.profile,
                targetId=target, targetDigest=description["targetDigest"],
                decision="approved", reason="Specification reviewed"))
            approved = model_loader.load(project)
            review = approved.records[rid]
            sources = review["extensions"]["reviewSourceBasis"]
            self.assertTrue(sources)
            self.assertEqual(reviews.describe(approved, approved.records[target])["reviewState"], "approved")
            aid = next(iter(sources.values()))["artifactId"]
            with (project / approved.records[aid]["path"]).open("a", encoding="utf8") as stream:
                stream.write("\nAdditional specification note.\n")
            changed = model_loader.load(project)
            self.assertEqual(reviews.describe(changed, changed.records[target])["reviewState"], "approved")
            spec = project / approved.records[aid]["path"]
            spec.write_text(spec.read_text(encoding="utf8").replace("pre[n]でfullの場合", "pre[n]でfullの場合（変更）", 1), encoding="utf8")
            changed = model_loader.load(project)
            state = reviews.describe(changed, changed.records[target])
            self.assertEqual(state["reviewState"], "stale")
            self.assertTrue(state["reviewChanges"]["sources"])
            # Older records without review-time fingerprints fall back to the
            # anchor snapshot instead of retaining approval after an edit.
            path = project / ".sael/reviews" / (rid + ".json")
            legacy = json.loads(path.read_text(encoding="utf8"))
            del legacy["extensions"]["reviewSourceBasis"]
            path.write_text(json.dumps(legacy), encoding="utf8")
            changed = model_loader.load(project)
            self.assertEqual(reviews.describe(changed, changed.records[target])["reviewState"], "stale")

    def test_source_change_requires_review_even_when_anchor_resolves(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "fifo"
            shutil.copytree(root / "examples/sync_fifo", project)
            model = model_loader.load(project)
            trace = model.records["TR-RTL-006"]
            before = reviews.describe(model, trace)
            self.assertTrue(before["canApprove"])
            reviews.write(project, model, "/api/v1/reviews", dict(
                expectedSnapshotId=model.snapshot_id, profileId=model.profile,
                targetId=trace["id"], targetDigest=before["targetDigest"],
                decision="approved", reason="Source reviewed"))
            approved = model_loader.load(project)
            self.assertEqual(reviews.describe(approved, approved.records[trace["id"]])["reviewState"], "approved")

            # An edit outside the anchored ranges still changes the source
            # version. The original anchors can be resolved after the edit.
            rtl = project / approved.records["ART-RTL"]["path"]
            original_rtl = rtl.read_bytes()
            with rtl.open("a", encoding="utf8") as stream:
                stream.write("\n// revised source\n")
            changed = model_loader.load(project)
            self.assertTrue(all(a["anchorId"] in changed.resolved for a in trace["anchors"]))
            state = reviews.describe(changed, changed.records[trace["id"]])
            self.assertEqual(state["reviewState"], "stale")
            self.assertTrue(state["reviewChanges"]["sources"])
            self.assertIn(state["previousReviewId"], changed.records)
            self.assertNotIn(trace["id"], changed.reviews)

            rtl.write_bytes(original_rtl)
            basis = approved.reviews[trace["id"]]["extensions"]["traceReviewBasis"]["sources"]
            spec = next(entry["artifactId"] for entry in basis.values()
                        if approved.records[entry["artifactId"]]["artifactKind"] == "spec")
            with (project / approved.records[spec]["path"]).open("a", encoding="utf8") as stream:
                stream.write("\nAdditional specification note.\n")
            changed = model_loader.load(project)
            state = reviews.describe(changed, changed.records[trace["id"]])
            self.assertEqual(state["reviewState"], "approved")
            spec_path = project / approved.records[spec]["path"]
            spec_path.write_text(spec_path.read_text(encoding="utf8").replace("受理時に対応pointer", "受理時に対応するpointer", 1), encoding="utf8")
            changed = model_loader.load(project)
            state = reviews.describe(changed, changed.records[trace["id"]])
            self.assertEqual(state["reviewState"], "stale")
            self.assertTrue(state["reviewChanges"]["sources"])


if __name__ == "__main__":
    unittest.main()
