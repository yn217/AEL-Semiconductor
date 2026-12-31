from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from finding_ledger import CAUSES, FindingLedger, LedgerError

SCOPE = dict(scopeId="S1", projectId="P", snapshotId="N1", profileId="pf", mode="m",
             instance="i", resource="r", observation="t")
FULL = {"searchedRanges": ["ch1-ch9"], "unanalyzedRanges": [], "unresolvedReferenceRefs": []}


def cand(fid, cond=None, **kw):
    c = dict(findingId=fid, scopeId="S1", symptom="UNDEFINED_OUTPUT_CANDIDATE",
             causeCandidates=["GAP-001", "GAP-004"], target="write_accept",
             condition=cond or {"full": 1, "rd_req": 1, "wr_req": 1}, originRefs=["CMB-" + fid],
             evidenceRefs=["EVID-1"], searchManifestRef="SEARCH-1", version=1)
    c.update(kw)
    return c


def advance(led, fid, *path):
    for s in path:
        led.transition(fid, s, "designer")


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.led = FindingLedger(SCOPE)

    def confirmed(self, fid="F1", cause="GAP-004"):
        self.led.ingest(cand(fid), {"detector": "combo", "pass": 1})
        advance(self.led, fid, "TRIAGED", "INVESTIGATING", "REVIEW_PENDING")
        self.led.transition(fid, "CONFIRMED", "designer", authority="designer", rootCause=cause,
                            review={"independent": True}, manifest=FULL)

    def test_taxonomy_has_20_causes(self):
        self.assertEqual(sorted(CAUSES), [f"GAP-{i:03d}" for i in range(1, 21)])

    def test_ingest_rejections(self):
        self.assertIn("unknown_cause:GAP-099", self.led.ingest(cand("A", causeCandidates=["GAP-099"]), {}))
        self.assertIn("no_evidence", self.led.ingest(cand("B", evidenceRefs=[]), {}))
        bad = cand("C", scope=dict(SCOPE, mode="other"))
        self.assertIn("scope_mismatch", self.led.ingest(bad, {}))
        self.assertEqual(len(self.led.rejected), 3)

    def test_malformed_candidates_and_mismatched_scope_are_quarantined(self):
        self.assertIn('invalid_cause_candidates', self.led.ingest(cand('A', causeCandidates=[]), {}))
        self.assertIn('invalid_cause_candidates', self.led.ingest(cand('B', causeCandidates=[{}]), {}))
        self.assertIn('scope_mismatch', self.led.ingest(cand('C', scopeId='other'), {}))
        self.assertIn('scope_mismatch', self.led.ingest(cand('D', scope=None), {}))
        self.assertFalse(self.led.findings)

    def test_symptom_and_cause_separate_and_candidate_state(self):
        self.led.ingest(cand("A"), {"detector": "d"})
        f = self.led.findings["A"]
        self.assertEqual((f["status"], f["rootCause"], f["severity"]), ("CANDIDATE", None, "UNASSESSED"))

    def test_ai_cannot_confirm_or_close(self):
        self.led.ingest(cand("A"), {})
        advance(self.led, "A", "TRIAGED", "INVESTIGATING", "REVIEW_PENDING")
        with self.assertRaises(LedgerError):
            self.led.transition("A", "CONFIRMED", "ai", authority="designer", rootCause="GAP-004",
                                review={"independent": True}, manifest=FULL)

    def test_confirm_requires_complete_search_and_review(self):
        self.led.ingest(cand("A"), {})
        advance(self.led, "A", "TRIAGED", "INVESTIGATING", "REVIEW_PENDING")
        partial = dict(FULL, unanalyzedRanges=["p300-310"])
        kw = dict(authority="designer", rootCause="GAP-004", review={"independent": True})
        with self.assertRaisesRegex(LedgerError, "search_incomplete"):
            self.led.transition("A", "CONFIRMED", "designer", manifest=partial, **kw)
        with self.assertRaisesRegex(LedgerError, "search_incomplete"):
            self.led.transition("A", "CONFIRMED", "designer", manifest={"searchedRanges": []}, **kw)
        for incomplete in (dict(FULL, truncated=True), dict(FULL, complete=False)):
            with self.assertRaisesRegex(LedgerError, "search_incomplete"):
                self.led.transition("A", "CONFIRMED", "designer", manifest=incomplete, **kw)
        with self.assertRaisesRegex(LedgerError, "independent_review"):
            self.led.transition("A", "CONFIRMED", "designer", authority="designer", rootCause="GAP-004",
                                review={}, manifest=FULL)

    def test_refute_and_defer_need_fields(self):
        self.led.ingest(cand("A"), {})
        advance(self.led, "A", "TRIAGED", "INVESTIGATING", "REVIEW_PENDING")
        with self.assertRaises(LedgerError):
            self.led.transition("A", "REFUTED", "designer")
        self.led.transition("A", "REFUTED", "designer", refutationEvidence="ch5 defines it")
        self.led.ingest(cand("B"), {})
        with self.assertRaises(LedgerError):
            self.led.transition("B", "DEFERRED", "designer", reason="x")
        self.led.transition("B", "DEFERRED", "designer", reason="x", owner="o", due="2027-01-01", approval="AP")

    def test_fix_commit_alone_does_not_close(self):
        self.confirmed()
        with self.assertRaises(LedgerError):
            self.led.transition("F1", "FIX_PLANNED", "designer")
        self.led.transition("F1", "FIX_PLANNED", "designer", approvedTarget="spec/ch5")
        self.assertEqual(self.led.findings["F1"]["fix"]["route"], "spec_change")
        advance(self.led, "F1", "FIX_IN_PROGRESS")
        with self.assertRaises(LedgerError):
            self.led.transition("F1", "FIX_VERIFIED", "designer", artifact="commit abc")
        self.led.transition("F1", "FIX_VERIFIED", "designer", artifact="abc", regression="run1",
                            impactReassessed=True)
        with self.assertRaises(LedgerError):
            self.led.transition("F1", "CLOSED", "designer", commitOnly=True, review=True, residualChecked=True)
        with self.assertRaises(LedgerError):
            self.led.transition("F1", "CLOSED", "ai", review=True, residualChecked=True)
        with self.assertRaises(LedgerError):
            self.led.transition("F1", "CLOSED", "designer", review=True, residualChecked=True,
                                unanalyzedSourcesAffect=True)
        self.led.transition("F1", "CLOSED", "designer", review=True, residualChecked=True)
        self.assertEqual(self.led.coverage()["fixVerifiedRatio"], 1.0)

    def test_merge_split_history(self):
        self.led.ingest(cand("A"), {"detector": "combo"})
        self.led.ingest(cand("B", originRefs=["SEQ-9"], evidenceRefs=["EVID-2"]), {"detector": "seq"})
        self.led.ingest(cand("C", cond={"full": 0}), {"detector": "x"})
        self.assertEqual(self.led.duplicate_groups(), [["A", "B"]])
        with self.assertRaises(LedgerError):
            self.led.merge("A", "C", "designer")
        self.led.merge("A", "B", "designer")
        a = self.led.findings["A"]
        self.assertEqual(a["originRefs"], ["CMB-A", "SEQ-9"])
        self.assertEqual(a["mergedFrom"][0]["id"], "B")
        self.assertEqual(self.led.findings["B"]["supersededBy"], "A")
        ids = self.led.split("A", [dict(findingId="A1", condition={"full": 1, "rd_req": 1}),
                                   dict(findingId="A2", condition={"full": 1, "wr_req": 1})], "designer")
        self.assertEqual(self.led.findings["A"]["supersededBy"], ids)
        with self.assertRaises(LedgerError):
            self.led.split("C", [dict(findingId="C1", condition={"a": 1}),
                                 dict(findingId="C2", condition={"a": 1})], "designer")

    def test_merge_cannot_create_cycles_or_inherit_old_confirmation(self):
        self.confirmed("A")
        self.led.ingest(cand("B"), {})
        self.led.merge("A", "B", "designer")
        self.assertEqual(self.led.findings["A"]["status"], "STALE")
        with self.assertRaises(LedgerError):
            self.led.merge("B", "A", "designer")
        with self.assertRaises(LedgerError):
            self.led.split("B", [dict(findingId="B1", condition={"x": 1}),
                                  dict(findingId="B2", condition={"x": 2})], "designer")

    def test_ai_identity_cannot_transition_or_merge(self):
        self.led.ingest(cand("A"), {})
        self.led.ingest(cand("B"), {})
        with self.assertRaises(LedgerError):
            self.led.transition("A", "TRIAGED", "AI:provider")
        with self.assertRaises(LedgerError):
            self.led.merge("A", "B", "AI")

    def test_stale_and_reopen(self):
        self.confirmed()
        self.assertEqual(self.led.mark_changed({"rtl"}), ["F1"])
        self.assertEqual(self.led.findings["F1"]["status"], "STALE")
        self.assertEqual(self.led.coverage()["confirmed"], 0)
        self.led.reopen("F1", "designer")
        self.assertEqual(self.led.findings["F1"]["status"], "REOPENED")

    def test_coverage_independent_counts(self):
        for i in range(4):
            self.led.ingest(cand(f"X{i}", cond={"n": i}), {})
        self.confirmed("F1")
        cov = self.led.coverage()
        self.assertEqual((cov["detected"], cov["confirmed"], cov["completenessClaim"]), (5, 1, False))
        self.assertEqual(cov["fixVerifiedRatio"], 0.0)

    def test_illegal_transition_and_ai_severity(self):
        self.led.ingest(cand("A"), {})
        with self.assertRaises(LedgerError):
            self.led.transition("A", "CLOSED", "designer")
        with self.assertRaises(LedgerError):
            self.led.set_severity("A", "HIGH", "ai")
        self.led.set_severity("A", "HIGH", "designer")


if __name__ == "__main__":
    unittest.main()
