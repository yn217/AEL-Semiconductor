import copy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import plan_assessments as ledger
from api_read import View


class AssessmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = model_loader.load(ROOT / "examples" / "sync_fifo")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.model = copy.copy(self.original)
        self.model.root = Path(self.temp.name)
        req = next(r for r in self.model.by_kind["Requirement"]
                   if r["verificationScope"] == "leaf" and self.model.profile in r["applicability"]["profiles"]
                   and r["acceptance"] and any(a in self.model.resolved for a in r["sourceAnchors"]))
        self.key = (req["id"], req["acceptance"][0]["id"], "FUNC")
        self.body = dict(snapshotId=self.model.snapshot_id, requirementId=self.key[0], acceptanceId=self.key[1],
                         viewpoint=self.key[2], revision=0, action="draft", decision="NA", actor="author",
                         reason="Spec excludes this case",
                         sourceAnchorRefs=[next(a for a in req["sourceAnchors"] if a in self.model.resolved)])

    def test_review_is_separate_versioned_and_snapshot_bound(self):
        self.assertIsNone(ledger.load(self.model, *self.key)["assessment"])
        draft = ledger.submit(self.model, self.body)
        self.assertEqual(ledger.state(draft), "candidate")
        review = {k: v for k, v in self.body.items() if k != "sourceAnchorRefs"}
        review.update(action="review", decision="approved", revision=1)
        with self.assertRaises(ValueError):
            ledger.submit(self.model, review)
        review["actor"] = "reviewer"
        approved = ledger.submit(self.model, review)
        self.assertEqual(ledger.state(approved), "NA")
        self.assertEqual(ledger.load(self.model, *self.key)["revision"], 2)
        with self.assertRaises(ledger.Conflict):
            ledger.submit(self.model, self.body)
        with self.assertRaises(ledger.Conflict):
            ledger.submit(self.model, dict(self.body, snapshotId="old"))
        view = View(self.model)
        code, result = view.get("/api/v1/verification-plan",
                                dict(profile=self.model.profile, snapshot=view.snapshot))
        self.assertEqual(code, 200)
        self.assertEqual(result["data"]["assessmentCounts"]["NA"], 1)

    def test_missing_or_unrelated_evidence_is_rejected(self):
        for refs in ([], ["UNKNOWN"], self.body["sourceAnchorRefs"] * 2):
            with self.assertRaises(ValueError):
                ledger.submit(self.model, dict(self.body, sourceAnchorRefs=refs))
        self.assertFalse((Path(self.temp.name) / ".sael-workbench").exists())

    def test_projection_counts_hidden_entries_without_retaining_their_payloads(self):
        ledger.submit(self.model, self.body)
        ledger.submit(self.model, dict(self.body, viewpoint="BND"))
        pair = self.key[:2]
        counts, visible = ledger.projection(self.model, {pair}, set())
        self.assertEqual(counts, dict(not_assessed=15, candidate=2, applicable=0, NA=0))
        self.assertEqual(visible, {})
        counts, visible = ledger.projection(self.model, {pair}, {pair})
        self.assertEqual(visible, {self.key: "candidate", (*pair, "BND"): "candidate"})
        self.assertEqual(counts["candidate"], 2)
        self.assertEqual(len(ledger.current(self.model)), 2)

    def test_projection_cache_refreshes_after_commits(self):
        from unittest.mock import patch
        pair = self.key[:2]
        cache = ledger.ProjectionCache(self.model, {pair})
        counts, visible = cache.page({pair})
        self.assertEqual(counts["not_assessed"], 17)
        ledger.submit(self.model, self.body)
        counts, visible = cache.page({pair})
        self.assertEqual((counts["candidate"], visible[self.key]), (1, "candidate"))
        with patch.object(ledger, "projection", side_effect=AssertionError("unexpected full scan")):
            self.assertEqual(cache.page(set())[0]["candidate"], 1)
        review = {k: v for k, v in self.body.items() if k != "sourceAnchorRefs"}
        review.update(action="review", decision="approved", actor="reviewer", revision=1)
        ledger.submit(self.model, review)
        counts, visible = cache.page({pair})
        self.assertEqual((counts["NA"], counts["candidate"], visible[self.key]), (1, 0, "NA"))
