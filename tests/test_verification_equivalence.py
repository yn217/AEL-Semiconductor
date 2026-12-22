import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import verification_equivalence as ve

HUMAN = dict(kind="human", id="reviewer1")


def proposal(**over):
    args = dict(proposal_id="MP1", survivor_id="P1", source_ids=["P2"],
                obligation_map=[dict(sourceId="P2", sourceObligation="O2", survivorExpectation="E1")],
                old_evidence=[dict(sourceId="P2", ref="run-7")],
                impact_links=[dict(ref="REQ-1", kind="requirement")],
                profile_id="prof", semantic_version="1")
    args.update(over)
    return ve.create_merge_proposal(**args)


class MergeTests(unittest.TestCase):
    def test_proposal_holds_required_fields(self):
        p = proposal()
        self.assertEqual(p["survivorId"], "P1")
        self.assertEqual(p["sourceIds"], ["P2"])
        self.assertEqual(p["obligationMap"][0]["survivorExpectation"], "E1")
        self.assertEqual(p["oldEvidence"][0]["ref"], "run-7")
        self.assertEqual(p["impactLinks"][0]["ref"], "REQ-1")
        self.assertEqual(p["unresolved"], [])

    def test_catalog_unchanged_before_approval(self):
        cat = ve.new_catalog(["P1", "P2"])
        before = copy.deepcopy(cat)
        proposal()
        self.assertEqual(cat, before)

    def test_approval_keeps_alias_history_and_no_delete(self):
        cat = ve.new_catalog(["P1", "P2"])
        before = copy.deepcopy(cat)
        new, approved = ve.approve(proposal(), cat, HUMAN, "prof", "1")
        self.assertEqual(cat, before)
        self.assertIn("P2", new["patterns"])
        self.assertEqual(new["patterns"]["P2"]["status"], "superseded")
        self.assertEqual(new["aliases"], {"P2": "P1"})
        self.assertEqual(ve.resolve(new, "P2"), "P1")
        self.assertEqual(new["replacements"][0]["from_"], "P2")
        self.assertEqual(new["history"][0]["sourceIds"], ["P2"])
        self.assertEqual(approved["state"], "approved")

    def test_old_evidence_not_migrated(self):
        new, _ = ve.approve(proposal(), ve.new_catalog(["P1", "P2"]), HUMAN, "prof", "1")
        self.assertEqual(new["legacyEvidence"][0]["ref"], "run-7")
        self.assertFalse(new["legacyEvidence"][0]["migratedToSurvivor"])

    def test_ai_approval_refused(self):
        with self.assertRaises(ValueError):
            ve.approve(proposal(), ve.new_catalog(["P1", "P2"]),
                       dict(kind="ai", id="m"), "prof", "1")

    def test_unmapped_source_is_unresolved_and_blocks_approval(self):
        p = proposal(obligation_map=[])
        self.assertTrue(p["unresolved"])
        with self.assertRaises(ValueError):
            ve.approve(p, ve.new_catalog(["P1", "P2"]), HUMAN, "prof", "1")

    def test_unknown_profile_is_unresolved(self):
        p = proposal(profile_id=None)
        self.assertTrue(p["unresolved"])

    def test_profile_or_version_mismatch_refused(self):
        cat = ve.new_catalog(["P1", "P2"])
        with self.assertRaises(ValueError):
            ve.approve(proposal(), cat, HUMAN, "other", "1")
        with self.assertRaises(ValueError):
            ve.approve(proposal(), cat, HUMAN, "prof", "2")

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            proposal(source_ids=[])
        with self.assertRaises(ValueError):
            proposal(source_ids=["P1"])
        with self.assertRaises(ValueError):
            proposal(source_ids=["P2", "P2"])
        with self.assertRaises(ValueError):
            proposal(old_evidence=[dict(sourceId="X", ref="r")])

    def test_inactive_or_missing_pattern_refused(self):
        with self.assertRaises(ValueError):
            ve.approve(proposal(), ve.new_catalog(["P1"]), HUMAN, "prof", "1")

    def test_double_approval_and_reject(self):
        cat = ve.new_catalog(["P1", "P2"])
        new, approved = ve.approve(proposal(), cat, HUMAN, "prof", "1")
        with self.assertRaises(ValueError):
            ve.approve(approved, new, HUMAN, "prof", "1")
        rejected = ve.reject(proposal(), HUMAN)
        self.assertEqual(rejected["state"], "rejected")
        self.assertEqual(cat["patterns"]["P2"]["status"], "active")

    def test_resolve_unknown(self):
        self.assertIsNone(ve.resolve(ve.new_catalog(["P1"]), "ZZ"))


if __name__ == "__main__":
    unittest.main()
