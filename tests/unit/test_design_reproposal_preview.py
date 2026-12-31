"""EXT-142 historical alternative controls."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.review.design_reproposal_preview import preview_reproposal, rejection_history, review_history_preview


def fixture():
    old = dict(kind="DesignDecision", id="DD", revision=1, owner="designer", title="FIFO",
               profileId="P", componentRef="FIFO", instancePath="top.fifo", assumptionRefs=[],
               question="Write when full?",
               alternatives=[dict(id="KEEP", description="Reject write", tradeoffs="", disposition="selected"),
                             dict(id="OVER", description="Overwrite", tradeoffs="Data loss", disposition="rejected")],
               selectedAlternativeId="KEEP", rationale="Preserve data", requirementRefs=["REQ"],
               sourceAnchorRefs=["ANC"], supersedesRef=None)
    new = deepcopy(old)
    new.update(revision=2, supersedesRef=dict(id="DD", revision=1))
    new["alternatives"][1].update(description="Overwrite after explicit flush", disposition="deferred",
                                  tradeoffs="Needs flush review")
    ref = dict(id="DD", revision=1, alternativeId="OVER")
    scope = ("P", "FIFO", "top.fifo")
    return old, new, ref, scope


class ReproposalPreviewTest(unittest.TestCase):
    def test_changed_proposal_preserves_history(self):
        old, new, ref, scope = fixture()
        before = deepcopy((old, new))
        r = preview_reproposal([old], ref, new, "OVER", scope, scope, ["ANC-NEW"])
        self.assertEqual(r["status"], "reproposal_pending_review")
        self.assertEqual(r["origin"]["reason"], "Data loss")
        self.assertFalse(r["approvable"])
        self.assertEqual((old, new), before)
        rows = rejection_history([old, new])["entries"]
        self.assertEqual({(r["revision"], r["disposition"]) for r in rows},
                         {(1, "rejected"), (2, "deferred")})

    def test_reason_change_is_repeat_and_evidence_is_required(self):
        old, new, ref, scope = fixture()
        new["alternatives"][1].update(description="  Overwrite  ", tradeoffs="New reason")
        self.assertEqual(preview_reproposal([old], ref, new, "OVER", scope, scope, ["ANC"])["status"], "repeat")
        new["alternatives"][1]["description"] = "Overwrite after flush"
        self.assertEqual(preview_reproposal([old], ref, new, "OVER", scope, scope)["status"], "needs_context")

    def test_scope_duplicate_and_missing_reason(self):
        old, new, ref, scope = fixture()
        self.assertEqual(preview_reproposal([old], ref, new, "OVER", scope, ("Q", "FIFO", "top.fifo"))["status"],
                         "unknown")
        self.assertEqual(preview_reproposal([old, old], ref, new, "OVER", scope, scope)["status"], "history_conflict")
        old["alternatives"][1]["tradeoffs"] = ""
        self.assertEqual(preview_reproposal([old], ref, new, "OVER", scope, scope)["status"], "unknown")

    def test_existing_review_ledger_keeps_reason(self):
        from types import SimpleNamespace
        review = dict(id="R1", kind="Review", targetId="T1", targetDigest="digest-T1", decision="rejected",
                      reason="Wrong endpoint", reviewer="human",
                      extensions=dict(profileId="P", traceReviewBasis=dict(fields={
                          "from": "A", "to": "B", "relation": "implements", "role": "main", "scope": "P"})))
        old = dict(id="T1", kind="Trace", **review["extensions"]["traceReviewBasis"]["fields"])
        new = dict(old, id="T2", to="C")
        model = SimpleNamespace(profile="P", records={"R1": review, "T1": old, "T2": new},
                                by_kind={"Review": [review]}, target_digest=lambda key: "digest-" + key)
        self.assertEqual(review_history_preview(model, "R1", "T1")["status"], "repeat")
        self.assertEqual(review_history_preview(model, "R1", "T2")["status"], "needs_context")
        r = review_history_preview(model, "R1", "T2", "Correct endpoint", ["ANC"])
        self.assertEqual((r["status"], r["origin"]["reason"]), ("reproposal_pending_review", "Wrong endpoint"))


if __name__ == "__main__":
    unittest.main()
