"""EXT-101 (#218): design decision read records. Candidate contract, provisional fixtures."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import design_decision as dd

BASE = {
    "kind": "DesignDecision", "id": "DD-FIFO-FULL", "revision": 1, "owner": "designer", "title": "Full write policy",
    "componentRef": "SYNC_FIFO", "question": "Write when full?",
    "alternatives": [
        {"id": "ALT-DROP", "description": "Reject write", "tradeoffs": "", "disposition": "selected"},
        {"id": "ALT-OVER", "description": "Overwrite", "tradeoffs": "loses data", "disposition": "rejected"}],
    "selectedAlternativeId": "ALT-DROP", "rationale": "data must not be lost",
    "requirementRefs": ["REQ-FIFO-1"], "sourceAnchorRefs": ["ANC-1"], "supersedesRef": None,
}


def make(**kw):
    d = copy.deepcopy(BASE)
    d.update(kw)
    return d


class DesignDecision(unittest.TestCase):
    def test_normal_fields_are_separate(self):
        out = dd.read_records([make()], [{"id": "REQ-FIFO-1"}])
        row = out["rows"][0]
        self.assertEqual((row["decision"], row["rationale"], row["sourceAnchorRefs"]), ("Reject write", "data must not be lost", ["ANC-1"]))
        self.assertEqual(row["rejected"], [{"id": "ALT-OVER", "reason": "loses data"}])
        self.assertEqual((row["version"], row["approval"], out["diagnostics"]), ("current", "not_evaluated", []))

    def test_old_and_current_revisions_distinguished(self):
        new = make(revision=2, supersedesRef={"id": "DD-FIFO-FULL", "revision": 1})
        rows = dd.read_records([make(), new])["rows"]
        self.assertEqual([(r["revision"], r["version"]) for r in rows], [(2, "current"), (1, "superseded")])

    def test_undecided_and_unknown_rationale(self):
        d = make(selectedAlternativeId=None, rationale="unknown")
        d["alternatives"][0]["disposition"] = "deferred"
        row = dd.read_records([d])["rows"][0]
        self.assertEqual((row["decision"], row["rationaleConfirmed"]), ("undecided", False))

    def test_invalid_cases_reported_not_displayed(self):
        bad_rej = make()
        bad_rej["alternatives"][1]["tradeoffs"] = ""
        two = make()
        two["alternatives"][1]["disposition"] = "selected"
        cases = [bad_rej, two, make(selectedAlternativeId="ALT-OVER"), make(rationale=""), make(extra=1),
                 make(supersedesRef={"id": "DD-FIFO-FULL", "revision": 1})]
        out = dd.read_records(cases)
        self.assertEqual(out["rows"], [])
        self.assertEqual(len(out["diagnostics"]), 6)

    def test_duplicate_revision_reported(self):
        out = dd.read_records([make(), make()])
        self.assertEqual(out["rows"], [])
        self.assertTrue(any(g["errors"] == ["duplicate revision"] for g in out["diagnostics"]))

    def test_invalid_latest_revision_does_not_promote_older_record(self):
        out = dd.read_records([make(), make(revision=2, selectedAlternativeId="missing")])
        self.assertEqual(out["rows"][0]["version"], "superseded")
        self.assertEqual(out["diagnostics"][0]["status"], "invalid")

    def test_unresolved_requirement_ref_diagnosed_and_requirements_untouched(self):
        reqs = [{"id": "OTHER"}]
        snapshot = copy.deepcopy(reqs)
        row = dd.read_records([make()], reqs)["rows"][0]
        self.assertEqual(row["unresolvedRequirementRefs"], ["REQ-FIFO-1"])
        self.assertEqual(reqs, snapshot)

    def test_empty_requirement_inventory_is_not_an_unchecked_inventory(self):
        row = dd.read_records([make()], iter(()))['rows'][0]
        self.assertEqual(row['unresolvedRequirementRefs'], ['REQ-FIFO-1'])


if __name__ == "__main__":
    unittest.main()
