from pathlib import Path
import unittest

from sael.ai.authoring_inventory import inventory, chapter_work, review_handoff, integrate_reviews, progress, run_chapters, classify


class AuthoringInventoryTests(unittest.TestCase):
    def test_partial_profile_inventory_cannot_complete(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from sael.ai.authoring_inventory import project_inventory, check_inventory
        model = SimpleNamespace(snapshot_id='S', profile='P', stale=set(),
            records={key: dict(kind='Artifact', artifactKind='spec', profiles=['P']) for key in ('A', 'B')},
            sources={key: SimpleNamespace(hash=key) for key in ('A', 'B')})
        with patch('sael.source.source_inventory.IndexedLines', return_value=['Read shall hold.']):
            partial = project_inventory(model, ['A'])
            full = project_inventory(model)
        check_inventory(partial)
        check_inventory(full)
        self.assertEqual(partial['omittedProfileArtifacts'], ['B'])
        self.assertFalse(partial['complete'])
        self.assertTrue(full['complete'])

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

    def test_progress_recomputes_source_coverage_and_rejects_stale_work(self):
        manifest = self.manifest([dict(id="spec", lines=["Read shall hold."])])
        work = chapter_work(manifest, {}, terminology={}, shared_interface={})
        self.assertEqual(progress(manifest, dict(work, unassigned=[]), {})["unassigned"],
                         [manifest["units"][0]["id"]])
        stale = dict(work["tasks"][0], inventoryDigest="old")
        with self.assertRaisesRegex(ValueError, "stale chapter task"):
            progress(manifest, dict(work, tasks=[stale]), {})

    def test_real_source_to_pinned_independent_review(self):
        path = Path(__file__).resolve().parents[2] / "examples/sync_fifo/specs/fifo.md"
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
        a = dict(inputDigest=handoff["A"]["inputDigest"], findings=[], reviewerId='reviewer-a')
        self.assertEqual(integrate_reviews(handoff, {"A": a})["missingReviewers"], ["B"])
        with self.assertRaisesRegex(ValueError, 'distinct identities'):
            integrate_reviews(handoff, {"A": a, "B": a})
        both = integrate_reviews(handoff, {"A": a, "B": dict(a, reviewerId='reviewer-b')})
        self.assertEqual(both["state"], "awaiting_human_review")
        self.assertFalse(both["autoApproved"])
        with self.assertRaises(ValueError):
            integrate_reviews(handoff, {"A": dict(a, inputDigest="old")})
        with self.assertRaises(ValueError):
            review_handoff(dict(manifest, inventoryDigest="changed"), task, draft)

    def test_supplied_categories_repin_digest_and_unlisted_stay_unclassified(self):
        manifest = self.manifest([dict(id="spec", lines=["Read shall hold."]),
                                  dict(id="note", lines=["Full is a condition."])])
        first, second = (u["id"] for u in manifest["units"])
        classified = classify(manifest, {first: "要求"})
        self.assertEqual(next(u for u in classified["units"] if u["id"] == first)["classification"], "要求")
        self.assertEqual(next(u for u in classified["units"] if u["id"] == second)["classification"], "unclassified")
        self.assertNotEqual(classified["inventoryDigest"], manifest["inventoryDigest"])

    def test_unknown_category_or_unit_is_rejected(self):
        manifest = self.manifest([dict(id="spec", lines=["Read shall hold."])])
        ref = manifest["units"][0]["id"]
        with self.assertRaises(ValueError):
            classify(manifest, {ref: "規範"})
        with self.assertRaises(ValueError):
            classify(manifest, {"missing-unit": "要求"})

    def test_budget_stop_is_partial_and_keeps_pending_tasks(self):
        manifest = self.manifest([dict(id="spec", lines=["Read shall hold."])])
        ref = manifest["units"][0]["id"]
        work = chapter_work(manifest, {"normal": [ref]}, terminology={}, shared_interface={})
        result = run_chapters(work, lambda task: task["id"], budget_runs=2)
        self.assertEqual(result["state"], "partial")
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(len(result["pending"]), len(work["tasks"]) - 2)
        self.assertFalse(result["published"])

    def test_all_within_budget_is_complete_and_blocked_tasks_never_run(self):
        manifest = self.manifest([dict(id="spec", lines=["Read shall hold."])])
        ref = manifest["units"][0]["id"]
        work = chapter_work(manifest, {"normal": [ref]}, terminology={}, shared_interface={})
        ran = []
        result = run_chapters(work, lambda task: ran.append(task["id"]), budget_runs=len(work["tasks"]))
        self.assertEqual(result["state"], "complete")
        self.assertEqual(len(ran), len(work["tasks"]))
        blocked_work = dict(work, tasks=[dict(work["tasks"][0], state="blocked")])
        blocked = run_chapters(blocked_work, lambda task: ran.append(task["id"]), budget_runs=1)
        self.assertEqual(blocked["blocked"], [work["tasks"][0]["id"]])
        self.assertEqual(len(ran), len(work["tasks"]))


if __name__ == "__main__":
    unittest.main()
