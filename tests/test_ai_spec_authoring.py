from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_spec_authoring as a


class AuthoringTest(unittest.TestCase):
    def test_stage_order(self):
        done = []
        for s in a.STAGES:
            done = a.advance(done, s)
        self.assertIsNone(a.next_stage(done))
        with self.assertRaises(ValueError):
            a.advance([], "glossary")
        with self.assertRaises(ValueError):
            a.next_stage(["glossary"])
        with self.assertRaises(ValueError):
            a.advance([], "bogus")

    def test_regenerate_keeps_ids_and_diffs(self):
        ap = {"R1": {"id": "R1", "text": "a"}}
        same = a.regenerate(ap, [{"id": "R1", "text": "a"}])
        self.assertEqual(same["changeProposals"], [])
        r = a.regenerate(ap, [{"id": "R1", "text": "b"}, {"id": "R2", "text": "c"}])
        self.assertEqual(r["approved"]["R1"]["text"], "a")
        self.assertEqual(len(r["newCandidates"]), 1)
        ch = r["changeProposals"][0]
        self.assertEqual(ch["baseDigest"], a.digest("a"))
        with self.assertRaises(PermissionError):
            a.apply_change(ap, ch)
        self.assertEqual(a.apply_change(ap, ch, "me")["R1"]["text"], "b")
        with self.assertRaises(ValueError):
            a.apply_change({"R1": {"text": "z"}}, ch, "me")

    def test_source_edit_forbidden(self):
        with self.assertRaises(PermissionError):
            a.apply_source_edit("x")

    def test_candidates(self):
        self.assertIn("design_proposal_auto_confirmed",
                      a.check_candidate({"origin": "design_proposal", "state": "confirmed"}))
        self.assertEqual(a.check_candidate({"origin": "design_proposal", "text": "depth 8"}), [])
        self.assertIn("missing_source_evidence", a.check_candidate({"text": "t"}))
        self.assertIn("undefined_x_z_must_stay_tbd",
                      a.check_candidate({"text": "out is X", "sourceUnitRefs": ["s"]}))
        self.assertEqual(a.check_candidate({"text": "output is valid", "sourceUnitRefs": ["s"]}), [])
        self.assertEqual(a.classify_x_z("value 1'bz"), "TBD")

    def test_decision_and_rule_change(self):
        item = {"id": "D1"}
        with self.assertRaises(PermissionError):
            a.transition_decision(item, "decided")
        with self.assertRaises(ValueError):
            a.transition_decision(item, "done")
        self.assertEqual(a.transition_decision(item, "decided", "me")["decisionActor"], "me")
        self.assertEqual(a.review_rule_change("reject", "reject", "R1")["kind"], "none")
        r = a.review_rule_change("reject write when full", "allow write when full", "R1")
        self.assertEqual(r["decision"]["status"], "open")


if __name__ == "__main__":
    unittest.main()
