"""#333: trace check, navigation and the contract view's unknown handling (boundary / undefined / version cases)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import arbitration_contract as ac

CFG = {"requesters": 3, "pointer": 2}
INPUTS = [{"req": 0b111, "ready": 0}, {"req": 0b111, "ready": 1}]
GOOD = [{"grant": 0, "pointer": 2, "owner": None}, {"grant": 0, "pointer": 2, "owner": None}]


class TraceCheck(unittest.TestCase):
    def test_matching_trace_has_no_findings_and_is_marked_tentative(self):
        result = ac.check_trace(CFG, INPUTS, GOOD)
        self.assertEqual((result["findings"], result["unjudged"], result["tentative"]), ([], [], True))

    def test_keys_missing_from_observed_are_unjudged_not_pass(self):
        result = ac.check_trace(CFG, INPUTS, [{"grant": 0}, {"grant": 0}])
        self.assertEqual(result["findings"], [])
        self.assertEqual(len(result["unjudged"]), 4)

    def test_invalid_config_and_length_mismatch_are_rejected(self):
        for cfg in ({"requesters": 0, "pointer": 0}, {"requesters": 3, "pointer": 3}, {"requesters": 3}):
            with self.assertRaises(ValueError):
                ac.check_trace(cfg, INPUTS, GOOD)
        with self.assertRaises(ValueError):
            ac.check_trace(CFG, INPUTS, GOOD[:1])

    def test_pointer_fault_is_d02_and_owner_fault_is_d04(self):
        bad = [dict(GOOD[0]), dict(GOOD[1], pointer=1)]
        self.assertEqual([f["rule"] for f in ac.check_trace(CFG, INPUTS, bad)["findings"]], ["ARB-D02"])
        bad = [dict(GOOD[0]), dict(GOOD[1], owner=1)]
        self.assertEqual([f["rule"] for f in ac.check_trace(CFG, INPUTS, bad)["findings"]], ["ARB-D04"])

    def test_every_finding_carries_basis_and_resolvable_anchors(self):
        bad = [dict(GOOD[0], grant=1), dict(GOOD[1])]
        finding = ac.check_trace(CFG, INPUTS, bad)["findings"][0]
        self.assertEqual(finding["rule"], "ARB-D01")
        self.assertIn("tentative", finding["basis"])
        self.assertIsNone(finding["pattern_anchor"])
        for key in ("spec_anchor", "rtl_anchor"):
            self.assertEqual(ac.locate_from_anchor(finding[key])["rule"], "ARB-D01")

    def test_unknown_anchor_or_rule_does_not_resolve(self):
        self.assertIsNone(ac.locate_from_anchor("docs/43-arbitration-contract.md#ARB-D99"))
        self.assertIsNone(ac.locate_from_anchor("other.md#ARB-D01"))
        with self.assertRaises(ValueError):
            ac.locate({"rule": "ARB-D99"})


class ViewUnknowns(unittest.TestCase):
    SPEC = "# t\n2 initiators arbitrate.\n### REQ-AWA-001 a\nIDLE時のみAW要求を選択。\n### REQ-AWA-006 b\nline\n"

    def test_selection_is_unknown_when_the_spec_does_not_state_the_idle_condition(self):
        spec = self.SPEC.replace("IDLE時のみAW要求を選択。", "fixed priority only.")
        view = ac.view(spec, "s1", "p1", requests=[1, 0], state="IDLE")
        self.assertIsNone(view["requesterTable"]["rows"][0]["eligible"])
        self.assertEqual(view["requesterTable"]["selected"], ac.UNKNOWN)

    def test_missing_state_makes_eligibility_and_selection_unknown(self):
        view = ac.view(self.SPEC, "s1", "p1", requests=[1, 0])
        table = view["requesterTable"]
        self.assertEqual([r["eligible"] for r in table["rows"]], [None, False])
        self.assertEqual(table["selected"], ac.UNKNOWN)
        self.assertEqual(view["fairnessJudgment"]["status"], "unknown")

    def test_known_state_selects_and_view_without_requests_has_no_table(self):
        view = ac.view(self.SPEC, "s1", "p1", requests=[1, 0], state="IDLE")
        self.assertEqual(view["requesterTable"]["selected"], "initiator0")
        self.assertIsNone(ac.view(self.SPEC, "s1", "p1")["requesterTable"])

    def test_spec_without_rules_reports_unknowns_not_values(self):
        view = ac.view("# empty\n", "s1", "p1")
        self.assertIsNone(view["contract"]["pointerUpdate"])
        self.assertIn("requester count", view["contract"]["unknowns"])
        self.assertEqual(view["contract"]["pointerReset"], ac.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
