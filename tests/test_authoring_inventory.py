from pathlib import Path
import unittest

from sael.ai.authoring_inventory import inventory, chapter_work, review_handoff, integrate_reviews, progress


class AuthoringInventoryTests(unittest.TestCase):
    def manifest(self, artifacts):
        return inventory(artifacts, snapshot_id="S1", profile_id="P1")

    def test_unavailable_and_unassigned_remain_visible(self):
        manifest = self.manifest([dict(id="spec", lines=["# FIFO", "Read shall hold."]),
                                  dict(id="figure", lines=None)])
        self.assertFalse(manifest["complete"])
        work = chapter_work(manifest, {}, terminology={}, shared_interface={})
        self.assertEqual(work["unavailableArtifacts"], ["figure"])
        self.assertEqual(len(work["unassigned"]), 2)
        self.assertTrue(all(t["state"] == "pending" for t in work["tasks"]))
        self.assertFalse(progress(manifest, work, {})["readyForHumanReview"])

    def test_real_source_to_pinned_independent_review(self):
        path = Path(__file__).resolve().parents[1] / "examples/sync_fifo/specs/fifo.md"
        manifest = self.manifest([dict(id="fifo", lines=path.read_text(encoding="utf8").splitlines())])
        self.assertTrue(manifest["units"])
        ref = next(u["id"] for u in manifest["units"] if u["fetched"])
        work = chapter_work(manifest, {"normal": [ref]}, terminology={}, shared_interface={})
        task = next(t for t in work["tasks"] if t["chapterKey"] == "normal")
        draft = dict(id="D1", chapterKey="normal", sections=[], requirementCandidates=[],
                     decisions=[], unresolvedRefs=[], sourceUnitRefs=[ref], reviewState="draft")
        handoff = review_handoff(manifest, task, draft)
        self.assertEqual(handoff["A"]["inputDigest"], handoff["B"]["inputDigest"])
        self.assertFalse(handoff["A"]["peerConclusionIncluded"])
        a = dict(inputDigest=handoff["A"]["inputDigest"], findings=[])
        self.assertEqual(integrate_reviews(handoff, {"A": a})["missingReviewers"], ["B"])
        both = integrate_reviews(handoff, {"A": a, "B": a})
        self.assertEqual(both["state"], "awaiting_human_review")
        self.assertFalse(both["autoApproved"])
        with self.assertRaises(ValueError):
            integrate_reviews(handoff, {"A": dict(a, inputDigest="old")})
        with self.assertRaises(ValueError):
            review_handoff(dict(manifest, inventoryDigest="changed"), task, draft)


if __name__ == "__main__":
    unittest.main()
