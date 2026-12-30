"""Paired docs/83 acceptance checks. Expected counts and states come from the spec."""
import tests  # checkout bootstrap
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sael.analysis import spec_completeness as coverage
from sael.analysis.spec_completeness_scope import scope_rate
from sael.ai import ai_spec_review as review
from sael.core import exploration_queue as queue
from sael.source.source_completeness import approval_basis, extraction_status


SCOPE = dict(id="scope", snapshotId="S1", profileId="P1", catalogDigest="C",
             partitionDigest="P", ruleSetDigest="R", bounds={"depth": 3}, approvalState="approved")
GATE = dict(scopeFixed=True, cursorExhausted=True, missingMaterials=0, undecidedApplicability=0)
TIMES = ("2026-01-01T00:00:00Z", "2026-01-01T00:10:00Z", "2026-01-01T00:20:00Z")


def unit(key, fetched=True):
    return dict(id=key, origin="spec", fetched=fetched, status="extracted" if fetched else "unprocessed",
                sourceRef=key + "#source")


def counts(expected="1", enumerated="1", evaluated="1", reviewed="1"):
    return dict(expectedCount=expected, enumeratedCount=enumerated, evaluatedCount=evaluated,
                reviewedCount=reviewed, excludedCount="0", unknownCount="0",
                blockedCount="0", failedCount="0")


class SpecCompletenessAcceptance(unittest.TestCase):
    def test_ai_83_01_missing_figure_blocks_complete(self):
        normal = extraction_status([unit("paragraph")], expected_spec_ids=["paragraph"])
        self.assertTrue(normal["complete"])
        self.assertTrue(coverage.evaluate(SCOPE, {"source": counts()}, GATE)["complete"])
        missing = extraction_status([unit("paragraph"), unit("figure-caption", False)],
                                    expected_spec_ids=["paragraph", "figure-caption"])
        self.assertEqual(missing["unfetched"], ["figure-caption"])
        result = coverage.evaluate(SCOPE, {"source": counts()}, dict(GATE, missingMaterials=1))
        self.assertFalse(result["complete"])
        self.assertIn("missingMaterials is 1", result["blockers"])

    def test_ai_83_02_resume_keeps_targets_and_rejects_stale_lease(self):
        with TemporaryDirectory() as temp:
            path = str(Path(temp) / "queue.sqlite")
            db = queue.open_queue(path)
            run = dict(runId="R", projectId="P", snapshotId="S1", profileId="P1",
                       planId="plan", planRevision=1, inputDigest="digest", total="3")
            queue.create_run(db, run, TIMES[0])
            queue.save_page(db, "R", "0", [("0", "A"), ("1", "B")], "2", False, TIMES[0])
            lease = queue.acquire(db, "R", "first", TIMES[0], TIMES[1])
            db.close()
            db = queue.open_queue(path)
            try:
                queue.save_page(db, "R", "2", [("2", "C")], "3", True, TIMES[1])
                resumed = queue.acquire(db, "R", "resumed", TIMES[1], TIMES[2])
                self.assertEqual(resumed["targetKey"], "A")
                with self.assertRaises(queue.QueueError):
                    queue.commit_item(db, "R", "A", lease["leaseToken"], "proposed", TIMES[1])
                queue.commit_item(db, "R", "A", resumed["leaseToken"], "proposed", TIMES[1])
                self.assertEqual(queue.progress(db, "R")["total"], "3")
                self.assertEqual({r[0] for r in db.execute(
                    "SELECT target_key FROM exploration_item WHERE run_id='R'")}, {"A", "B", "C"})
            finally:
                db.close()

    def test_ai_83_03_missing_evidence_and_wrong_snapshot_rejected(self):
        self.assertTrue(approval_basis(dict(evidenceRefs=["A"]), [unit("A")])["approvable"])
        bad = approval_basis(dict(evidenceRefs=["missing"]), [unit("A")])
        self.assertEqual((bad["approvable"], bad["unknownEvidence"]), (False, ["missing"]))
        plan = review.build_plan("S1", "P1", ["A"], ["REQ"])
        self.assertTrue(review.reusable(plan, plan))
        self.assertFalse(review.reusable(plan, review.build_plan("S2", "P1", ["A"], ["REQ"])))
        self.assertFalse(review.reusable(plan, review.build_plan("S1", "P2", ["A"], ["REQ"])))

    def test_ai_83_04_model_proposal_cannot_self_approve(self):
        db = queue.open_queue()
        try:
            queue.create_run(db, dict(runId="R", projectId="P", snapshotId="S1", profileId="P1",
                                      planId="plan", planRevision=1, inputDigest="d", total="1"), TIMES[0])
            queue.save_page(db, "R", "0", [("0", "A")], "1", True, TIMES[0])
            lease = queue.acquire(db, "R", "model", TIMES[0], TIMES[1])
            with self.assertRaises(queue.QueueError):
                queue.commit_item(db, "R", "A", lease["leaseToken"], "reviewed", TIMES[0])
            queue.commit_item(db, "R", "A", lease["leaseToken"], "proposed", TIMES[0])
            self.assertEqual(queue.progress(db, "R")["items"], {"proposed": 1})
        finally:
            db.close()

    def test_comp_d01_approved_exclusions(self):
        got = scope_rate(dict(total=100, evaluated=60,
                              exclusions=[dict(id=f"E{i}", approved=True) for i in range(10)]))
        self.assertEqual((got["numerator"], got["denominator"]), (60, 90))
        with self.assertRaises(ValueError):
            scope_rate(dict(total=5, evaluated=0, exclusions=[dict(id=f"E{i}", approved=True) for i in range(6)]))

    def test_comp_d02_pending_exclusions_remain(self):
        exclusions = [dict(id=f"E{i}", approved=False) for i in range(10)]
        self.assertEqual(scope_rate(dict(total=100, evaluated=60, exclusions=exclusions))["denominator"], 100)
        exclusions[0]["approved"] = True
        self.assertEqual(scope_rate(dict(total=100, evaluated=60, exclusions=exclusions))["denominator"], 99)

    def test_comp_d03_zero_and_unknown_are_not_rates(self):
        self.assertEqual(scope_rate(dict(total=4, evaluated=1, exclusions=[]))["rate"], 0.25)
        for total in (0, None):
            result = scope_rate(dict(total=total, evaluated=0, exclusions=[]))
            self.assertIsNone(result["rate"])
            self.assertTrue(result["reason"])

    def test_comp_d04_missing_caption_blocks_source(self):
        self.assertTrue(extraction_status([unit("paragraph")])["complete"])
        result = extraction_status([unit("paragraph"), unit("caption", False)])
        self.assertFalse(result["complete"])
        self.assertEqual(result["unfetched"], ["caption"])

    def test_comp_d05_higher_order_unexplored_is_visible(self):
        full = coverage.evaluate(SCOPE, {"interaction": counts(), "state/time": counts()}, GATE)
        self.assertTrue(full["complete"])
        partial = coverage.evaluate(SCOPE, {"interaction": counts("100", "50", "50", "50"),
                                           "state/time": counts("100", "0", "0", "0")},
                                    dict(GATE, cursorExhausted=False))
        self.assertFalse(partial["complete"])
        self.assertIn("interaction: not fully enumerated", partial["blockers"])
        self.assertIn("state/time: not fully evaluated", partial["blockers"])

    def test_comp_d06_scope_versions_cannot_be_combined(self):
        dims = {"source": dict(expectedCount="1", enumeratedCount=1, evaluatedCount=1, reviewedCount=1)}
        current = coverage.make_scope(SCOPE, dims)
        self.assertEqual(coverage.combine_scopes([current, current], "source")["expectedCount"], "2")
        for change in (dict(snapshotId="S2"), dict(profileId="P2"), dict(partitionDigest="new"),
                       dict(catalogDigest="new"), dict(ruleSetDigest="new"), dict(bounds={"depth": 4})):
            old = coverage.make_scope(dict(SCOPE, **change), dims)
            with self.assertRaises(ValueError):
                coverage.combine_scopes([current, old], "source")


if __name__ == "__main__":
    unittest.main()
