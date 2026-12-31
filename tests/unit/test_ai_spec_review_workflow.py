from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.ai import ai_spec_review as review
from sael.ai.ai_spec_review_workflow import ReviewWorkflow, review_view, text_digest


class IndependentWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "review.sqlite3"
        self.workflow = ReviewWorkflow(self.path)
        self.plan = review.build_plan("snapshot", "profile", ["U1", "U2"], [])
        self.key = next(k for k in review.issue_target_keys(
            self.plan, applicability={("U1", "SR-04"): "applicable"})
            if k["targetId"] == "U1" and k["ruleId"] == "SR-04")
        self.units = {
            uid: dict(id=uid, snapshotId="snapshot", profileId="profile", text=text,
                      contentDigest=text_digest(text), artifactRef="spec", artifactHash="hash",
                      startLine=i, endLine=i, startColumn=1, endColumn=len(text) + 1)
            for i, (uid, text) in enumerate((("U1", "FIFO full"), ("U2", "read and write")), 1)
        }
        self.versions = {r: dict(modelVersion="local-" + r, promptVersion="v1") for r in ("A", "B")}

    def finding(self, payload, **changes):
        return dict(dict(targetKey=payload["targetKey"], ruleId=payload["rule"]["id"],
                         classification="missing_candidate", affectedRefs=["U1"], sourceAnchorRefs=["U1"],
                         searchScope={"units": ["U1", "U2"]}, missingUnits=[],
                         rationale="Priority needs review", alternativeInterpretations=[],
                         proposedDisposition="human_review"), **changes)

    def run_review(self, workers, budget, **kwargs):
        return self.workflow.run(self.plan, [self.key], self.units, {}, workers, self.versions, budget, **kwargs)

    def test_resume_independent_inputs_and_human_review(self):
        seen = []

        def worker(payload):
            seen.append(review.canonical(payload))
            finding = self.finding(payload)
            payload["sourceUnits"].clear()
            return [finding]

        first = self.run_review({"A": worker, "B": worker}, 1)
        self.assertEqual(first["state"], "partial")
        self.assertEqual(first["counts"], {"done": 1, "pending": 1})
        self.workflow = ReviewWorkflow(self.path)
        final = self.run_review({"A": worker, "B": worker}, 1)
        self.assertEqual(final["state"], "awaiting_human_review")
        self.assertFalse(final["autoApproved"])
        self.assertEqual(seen[0], seen[1])
        detail = self.workflow.detail(self.plan["id"], self.key["keyId"])
        self.assertEqual(detail["bundles"][0]["reportedBy"], ["A", "B"])
        self.assertFalse(detail["bundles"][0]["autoApproved"])
        self.assertEqual({a["role"] for a in detail["attempts"]}, {"A", "B"})
        self.assertTrue(all(a["outputRef"] for a in detail["attempts"]))

    def test_target_pages_keep_independent_passes_together(self):
        keys = [self.key, next(k for k in review.issue_target_keys(
            self.plan, applicability={("U1", "SR-04"): "applicable"})
            if k["keyId"] != self.key["keyId"])]
        self.workflow.run(self.plan, keys, self.units, {}, {"A": lambda p: []}, self.versions, 1)
        first = self.workflow.page(self.plan["id"], size=1, state="pending", target_page=True)
        self.assertEqual((first["totalTargets"], first["filteredTargets"], first["filtered"]), (2, 2, 4))
        self.assertEqual([r["role"] for r in first["items"]], ["A", "B"])
        self.assertEqual(first["next"], 1)
        second = self.workflow.page(self.plan["id"], offset=1, size=1, state="pending", target_page=True)
        self.assertEqual(len({r["targetKey"] for r in second["items"]}), 1)
        self.assertNotEqual(first["items"][0]["targetKey"], second["items"][0]["targetKey"])
        self.assertIsNone(second["next"])

    def test_invalid_evidence_retry_and_version_mismatch(self):
        bad = lambda p: [self.finding(p, sourceAnchorRefs=["ghost"])]
        result = self.run_review({"A": bad}, 1)
        self.assertEqual(result["counts"]["failed"], 1)
        good = lambda p: [self.finding(p)]
        self.run_review({"A": good}, 1, retry_failed=True)
        detail = self.workflow.detail(self.plan["id"], self.key["keyId"])
        self.assertEqual([a["state"] for a in detail["attempts"]], ["failed", "done"])
        self.versions["B"]["promptVersion"] = "v2"
        with self.assertRaises(review.ReviewError):
            self.run_review({"B": good}, 1)

    def test_digest_scope_and_incomplete_search(self):
        self.units["U1"]["text"] = "changed"
        with self.assertRaises(review.ReviewError):
            self.run_review({}, 0)
        self.units["U1"]["text"] = "FIFO full"
        partial = lambda p: [self.finding(p, searchScope={"units": ["U1"]})]
        self.run_review({"A": partial}, 1)
        detail = self.workflow.detail(self.plan["id"], self.key["keyId"])
        finding = detail["sides"]["A"]["findings"][0]
        self.assertEqual(finding["classification"], "incomplete_search")
        self.assertEqual(finding["missingUnits"], ["U2"])

    def test_unavailable_and_empty_results_never_complete(self):
        self.units["U2"]["text"] = None
        result = self.run_review({"A": lambda p: self.fail("worker called")}, 1)
        self.assertEqual(result["counts"]["blocked"], 1)
        self.assertEqual(result["state"], "partial")
        other = Path(self.tmp.name) / "other.sqlite3"
        self.units["U2"]["text"] = "read and write"
        wf = ReviewWorkflow(other)
        result = wf.run(self.plan, [self.key], self.units, {}, {"A": lambda p: []}, self.versions, 1)
        self.assertEqual(result["counts"]["failed"], 1)

    def test_read_view_stale_and_missing_database(self):
        model = SimpleNamespace(snapshot_id="snapshot", profile="profile", stale=set(),
                                records={"spec": {"artifactKind": "spec"}},
                                sources={"spec": SimpleNamespace(hash="hash", read=lambda first, n: [
                                    ["FIFO full", "read and write"][first - 1]])})
        missing = Path(self.tmp.name) / "missing.sqlite3"
        self.assertEqual(review_view(model, missing)["state"], "empty")
        self.assertFalse(missing.exists())
        self.run_review({"A": lambda p: [self.finding(p)]}, 1)
        view = review_view(model, self.path, plan_id=self.plan["id"], target_id=self.key["keyId"])
        self.assertEqual(view["detail"]["anchors"]["U1"]["text"], "FIFO full")
        model.snapshot_id = "new"
        self.assertEqual(review_view(model, self.path, plan_id=self.plan["id"])["state"], "stale")
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
