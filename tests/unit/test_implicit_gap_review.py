from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gap_review as gr
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_implicit_gap import SRC, probe, rule
from gap_search_fixture import search_manifest


class ImplicitGapReviewTest(unittest.TestCase):
    def run_reg(self, probes, rules, inspected=SRC):
        return gr.register_implicit_candidates(probes, rules, search_manifest(inspected, rules), "v1", "P1")

    def test_missing_becomes_unconfirmed_candidate_state(self):
        states, unjudged, findings = self.run_reg([probe(), probe(obs="free_slot")], [rule("R6")])
        self.assertEqual(len(states), 1)
        s = states[0]
        self.assertEqual((s.review, s.disposition, s.head, s.profile), ("candidate", "open", None, "P1"))
        self.assertRegex(s.gap_id, r"^GAP-[A-F0-9]{16}$")
        self.assertEqual(s.target_refs, ("MSHR:free_slot",))
        self.assertEqual((unjudged, len(findings)), ([], 2))

    def test_defined_control_registers_nothing(self):
        states, unjudged, _ = self.run_reg([probe()], [rule("R6")])
        self.assertEqual((states, unjudged), ([], []))

    def test_incomplete_search_is_unjudged_not_candidate(self):
        states, unjudged, _ = self.run_reg([probe()], [], inspected=SRC[:2])
        self.assertEqual(states, [])
        self.assertEqual(unjudged[0]["missingUnits"], ["REQ-MSHR-006"])

    def test_state_cannot_be_confirmed_without_basis(self):
        states, _, _ = self.run_reg([probe()], [])
        action = dict(id="a1", gapRef=states[0].gap_id, gapRevision=1, gapDigest=states[0].digest,
                      profileId="P1", previousActionId=None, reason="x", action="confirm", relatedRefs=[])
        with self.assertRaises(ValueError):
            gr.apply_action(states[0], action, verify_review=lambda a, **k: True, references={},
                            snapshot_id="s", rechecks={}, basis=None)

    def test_display_lines_flag_missing_without_assertion(self):
        _, _, findings = self.run_reg([probe(), probe(obs="free_slot")], [rule("R6")])
        lines = gr.implicit_gap_lines(findings)
        self.assertEqual(len(lines), 1)
        self.assertIn("根拠なし・欠落疑い", lines[0])
        self.assertIn("未定義の確定ではない", lines[0])

    def test_grev_at_01_missing_and_conflict_are_listed_apart_without_assertion(self):
        _, _, findings = self.run_reg([probe()], [rule("R1"), rule("R2", expected="exclude")])
        lines = gr.implicit_gap_lines(findings)
        self.assertEqual(len(lines), 1)
        self.assertIn("矛盾疑い（要確認）", lines[0])
        self.assertNotIn("根拠なし", lines[0])
        _, _, missing = self.run_reg([probe(obs="free_slot")], [rule("R6")])
        self.assertIn("根拠なし・欠落疑い", gr.implicit_gap_lines(missing)[0])

    def test_grev_at_02_conflicting_rules_keep_both_sides_without_priority(self):
        states, _, findings = self.run_reg([probe()], [rule("R1"), rule("R2", expected="exclude")])
        self.assertEqual(len(states), 1)
        self.assertEqual((states[0].review, states[0].disposition, states[0].head), ("candidate", "open", None))
        self.assertEqual(findings[0]["alternativeInterpretations"], ["exclude", "include"])
        self.assertEqual(findings[0]["humanConfirmed"], False)

    def test_rtl_origin_and_bad_probe_rejected(self):
        with self.assertRaises(ValueError):
            self.run_reg([probe()], [dict(rule("X"), origin="rtl")])
        with self.assertRaises(ValueError):
            self.run_reg([{}], [])


if __name__ == "__main__":
    unittest.main()
