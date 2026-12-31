"""#331/#333: arbitration analysis rules (docs/43 §9.2, ARB-D01..D05) and contract view (§9.4)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import arbitration_contract as arb


class Arbitration(unittest.TestCase):
    def test_unknown_presentation_and_priority_do_not_become_decisions(self):
        self.assertEqual(arb.grant_status(None, True), 'unknown')
        self.assertEqual(arb.stall_hold(False, True, False, None)['status'], 'unknown')

    def test_eligible_is_request_and_permit(self):
        self.assertIs(arb.eligible(True, True), True)
        self.assertIs(arb.eligible(True, False), False)
        self.assertIs(arb.eligible(False, None), False)
        self.assertIsNone(arb.eligible(True, None))
        with self.assertRaises(ValueError):
            arb.eligible(1, True)

    def test_d01_three_simultaneous_requests_follow_pointer_with_wrap(self):
        inc = "inclusive-wrap"
        self.assertEqual(arb.rr_select([True] * 3, 0, inc)["winner"], 0)
        self.assertEqual(arb.rr_select([True] * 3, 2, inc)["winner"], 2)
        result = arb.rr_select([True, False, False], 1, inc)
        self.assertEqual((result["winner"], result["order"]), (0, [1, 2, 0]))
        self.assertEqual(arb.rr_select([False] * 3, 1, inc)["status"], "none")

    def test_rr_exclusive_start_is_pointer_plus_one(self):
        result = arb.rr_select([True] * 3, 0, "exclusive-wrap")
        self.assertEqual((result["winner"], result["order"]), (1, [1, 2, 0]))

    def test_rr_unknown_and_invalid(self):
        inc = "inclusive-wrap"
        self.assertEqual(arb.rr_select([True, True], None, inc)["status"], "unknown")
        self.assertEqual(arb.rr_select([True, True], 0)["status"], "unknown")
        self.assertEqual(arb.rr_select([None, True], 0, inc)["status"], "unknown")
        self.assertEqual(arb.rr_select([None, True], 1, inc)["winner"], 1)
        for args in (([], 0), ([True], 1), ([True], -1), ([True], "0"), ([True], 0, "fixed")):
            with self.assertRaises(ValueError):
                arb.rr_select(*args)

    def test_present_and_accept_are_distinct(self):
        self.assertEqual(arb.grant_status(True, False), "presented_not_accepted")
        self.assertEqual(arb.grant_status(True, True), "accepted")
        self.assertEqual(arb.grant_status(False, False), "not_presented")
        self.assertEqual(arb.grant_status(False, True), "inconsistent")
        self.assertEqual(arb.grant_status(None, False), "unknown")

    def test_d02_pointer_updates_only_at_declared_event(self):
        kw = dict(winner=1, n=3, pointer=1)
        self.assertEqual(arb.pointer_next("accept", present=True, accept=False, **kw), dict(status="held", pointer=1))
        self.assertEqual(arb.pointer_next("accept", present=True, accept=True, **kw), dict(status="updated", pointer=2))
        self.assertEqual(arb.pointer_next("present", present=True, **kw)["pointer"], 2)
        self.assertEqual(arb.pointer_next("accept", winner=2, n=3, pointer=2, accept=True)["status"], "unknown")
        self.assertEqual(arb.pointer_next("accept", winner=2, n=3, pointer=2, accept=True, wrap_declared=True)["pointer"], 0)
        self.assertEqual(arb.pointer_next(None, accept=True, **kw)["status"], "unknown")
        self.assertEqual(arb.pointer_next("accept", **kw)["status"], "unknown")
        with self.assertRaises(ValueError):
            arb.pointer_next("accept", winner=3, n=3, pointer=0, accept=True)

    def test_d03_stall_grant_hold(self):
        self.assertEqual(arb.stall_hold(True, True, False, True)["status"], "hold")
        self.assertEqual(arb.stall_hold(False, True, False, True)["status"], "may_change")
        self.assertEqual(arb.stall_hold(False, True, False, False)["status"], "hold")
        self.assertEqual(arb.stall_hold(None, True, False, True)["status"], "unknown")
        self.assertEqual(arb.stall_hold(True, True, True, True)["status"], "not_applicable")
        with self.assertRaises(ValueError):
            arb.stall_hold("yes", True, False, True)

    def test_d04_lock_boundaries(self):
        self.assertEqual(arb.lock_state(True, True, False, True, None)["status"], "locked")
        self.assertEqual(arb.lock_state(True, True, True, True, None)["status"], "released")
        self.assertEqual(arb.lock_state(False, False, False, True, None)["status"], "unlocked")
        self.assertEqual(arb.lock_state(True, True, False, False, None)["status"], "unknown")
        self.assertEqual(arb.lock_state(True, True, False, False, "release")["status"], "released")
        self.assertEqual(arb.lock_state(True, True, False, False, "hold")["status"], "held_without_owner")
        self.assertEqual(arb.lock_state(False, False, True, True, None)["status"], "inconsistent")
        self.assertEqual(arb.lock_state(True, True, False, None, None)["status"], "unknown")
        with self.assertRaises(ValueError):
            arb.lock_state(True, True, False, True, "drop")

    def test_d05_fairness_needs_assumptions_and_is_never_proven_by_a_trace(self):
        req = ["continuous_request", "downstream_progress"]
        short = arb.fairness_verdict(4, req, ["continuous_request"])
        self.assertEqual((short["status"], short["missing"]), ("unknown", ["downstream_progress"]))
        self.assertEqual(arb.fairness_verdict(None, req, req)["status"], "unknown")
        self.assertEqual(arb.fairness_verdict(4, [], [])["status"], "unknown")
        ok = arb.fairness_verdict(4, req, req, observed_max_wait=3)
        self.assertEqual(ok["status"], "not_refuted_in_trace")
        self.assertEqual(arb.fairness_verdict(4, req, req, observed_max_wait=5)["status"], "violated")
        self.assertEqual(arb.fairness_verdict(4, req, ["continuous_request"], observed_max_wait=5)["status"], "unknown")
        with self.assertRaises(ValueError):
            arb.fairness_verdict(-1, req, req)


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import arbitration_contract as ac

SPEC = (ROOT / "examples/axi_write_arbiter/specs/axi_write_arbiter.md").read_text(encoding="utf8")


class ArbitrationContractTest(unittest.TestCase):
    def setUp(self):
        self.c = ac.build_contract(SPEC, "s1", "p1")

    def test_contract_from_spec(self):
        self.assertEqual(len(self.c["requesters"]), 2)
        self.assertEqual(self.c["pointerReset"], 0)
        self.assertIn("owner + 1", self.c["pointerUpdate"]["formula"])
        self.assertEqual(self.c["fairness"]["bound"], "none-specified")
        self.assertIn("lock rule", self.c["unknowns"])

    def test_rules_not_stated_in_the_spec_body_stay_unknown(self):
        spec = ("### REQ-AWA-001 AW arbitration\nfixed priority only.\n\n"
                "### REQ-AWA-006 Fairness\npointer never moves.\n")
        c = ac.build_contract(spec, "s", "p")
        self.assertEqual(c["eligibility"]["rule"], ac.UNKNOWN)
        self.assertEqual(c["pointerUpdate"]["formula"], ac.UNKNOWN)
        self.assertEqual(c["pointerUpdate"]["event"], ac.UNKNOWN)
        self.assertEqual(c["fairness"]["scope"], ac.UNKNOWN)
        self.assertIn("pointer wrap-around after last requester", c["unknowns"])

    def test_rule_sources_are_returned_with_their_spec_text(self):
        self.assertIn("IDLE時のみ", self.c["eligibility"]["text"])
        self.assertEqual(self.c["eligibility"]["anchor"], "REQ-AWA-001")
        self.assertIn("完了", self.c["pointerUpdate"]["text"])
        self.assertEqual(self.c["pointerUpdate"]["anchor"], "REQ-AWA-006")

    def test_placeholder_spec_body_gives_unknown_rules(self):
        spec = "2 initiator\n### REQ-AWA-001 AW\nTBD\n\n### REQ-AWA-006 Fairness\nTBD\n"
        c = ac.build_contract(spec, "s", "p")
        self.assertEqual(c["eligibility"]["rule"], ac.UNKNOWN)
        self.assertEqual(c["eligibility"]["text"], "TBD")
        self.assertEqual(c["pointerUpdate"]["formula"], ac.UNKNOWN)
        self.assertEqual(c["pointerUpdate"]["event"], ac.UNKNOWN)
        self.assertEqual(ac.requester_table(c, [1, 0], "IDLE")["rows"][0]["eligible"], None)

    def test_missing_sections_are_unknown(self):
        c = ac.build_contract("# empty", "s", "p")
        self.assertIsNone(c["pointerUpdate"])
        self.assertEqual(c["pointerReset"], ac.UNKNOWN)
        self.assertIn("requester count", c["unknowns"])

    def test_requester_count_accepts_requester_wording(self):
        c = ac.build_contract("3 requester\n### REQ-AWA-001 AW\nIDLE時のみ\n", "s", "p")
        self.assertEqual([r["id"] for r in c["requesters"]], ["initiator0", "initiator1", "initiator2"])

    def test_negated_requester_count_and_reset_value_stay_unknown(self):
        spec = ("9 initiator構成は対象外\n### REQ-AWA-001 AW\nIDLE時のみ\n\n"
                "### REQ-AWA-007 Reset\npointer=0にはしない\n")
        c = ac.build_contract(spec, "s", "p")
        self.assertEqual(c["requesters"], [])
        self.assertIn("requester count", c["unknowns"])
        self.assertEqual(c["pointerReset"], ac.UNKNOWN)

    def test_requester_table(self):
        self.assertEqual(ac.requester_table(self.c, [0, 1], "IDLE")["selected"], "initiator1")
        self.assertIsNone(ac.requester_table(self.c, [0, 0], "IDLE")["selected"])
        self.assertIsNone(ac.requester_table(self.c, [1, 0], "WRITE")["selected"])
        self.assertEqual(ac.requester_table(self.c, [1, 1], "IDLE")["selected"], ac.UNKNOWN)
        with self.assertRaises(ValueError):
            ac.requester_table(self.c, [1, 1, 1], "IDLE")

    def test_request_unknown_is_not_truthy_or_false(self):
        table = ac.requester_table(self.c, ['unknown', 0], 'IDLE')
        self.assertIsNone(table['rows'][0]['request'])
        self.assertIsNone(table['rows'][0]['eligible'])
        self.assertEqual(table['selected'], ac.UNKNOWN)
        self.assertIs(ac.requester_table(self.c, [0, None], 'WRITE')['rows'][1]['eligible'], False)

    def test_present_accept_complete_pointer(self):
        ev = [{"cycle": 1, "kind": "grant_present", "requester": 0},
              {"cycle": 2, "kind": "accept", "requester": 0},
              {"cycle": 5, "kind": "complete", "requester": 0}]
        t = ac.timeline(self.c, ev)
        self.assertEqual([e["pointerPost"] for e in t["events"]], [0, 0, 1])
        self.assertEqual(t["events"][1]["owner"], 0)
        self.assertEqual(t["issues"], [])

    def test_pointer_held_during_stall(self):
        ev = [{"cycle": 1, "kind": "grant_present", "requester": 1},
              {"cycle": 2, "kind": "grant_present", "requester": 1}]
        t = ac.timeline(self.c, ev)
        self.assertTrue(all(e["pointerPost"] == 0 for e in t["events"]))

    def test_anomalies_and_reset(self):
        t = ac.timeline(self.c, [{"cycle": 1, "kind": "accept", "requester": 0},
                                 {"cycle": 2, "kind": "bogus"}])
        self.assertEqual(len(t["issues"]), 2)
        ev = [{"cycle": 1, "kind": "grant_present", "requester": 1},
              {"cycle": 2, "kind": "accept", "requester": 1},
              {"cycle": 3, "kind": "complete", "requester": 1},
              {"cycle": 4, "kind": "reset"}]
        t = ac.timeline(self.c, ev)
        self.assertEqual(t["events"][2]["pointerPost"], ac.UNKNOWN)  # wrap after last requester is unstated
        self.assertEqual(t["events"][3]["pointerPost"], 0)

    def test_stale_on_snapshot_or_profile_change(self):
        self.assertEqual(ac.timeline(self.c, [], snapshot="s2")["status"], "stale")
        self.assertEqual(ac.timeline(self.c, [], profile="p2")["status"], "stale")
        self.assertEqual(ac.timeline(self.c, [], "s1", "p1")["status"], "current")

    def test_unstated_eligibility_rule_gives_unknown_not_idle_selection(self):
        spec = ("2 initiator\n### REQ-AWA-001 AW arbitration\nfixed priority only.\n\n"
                "### REQ-AWA-006 Fairness\npointer never moves.\n")
        c = ac.build_contract(spec, "s", "p")
        table = ac.requester_table(c, [1, 0], "IDLE")
        self.assertIsNone(table["rows"][0]["eligible"])
        self.assertEqual(table["selected"], ac.UNKNOWN)

    def test_unstated_pointer_update_rule_gives_unknown_pointer(self):
        spec = ("### REQ-AWA-001 AW arbitration\nfixed priority only.\n\n"
                "### REQ-AWA-006 Fairness\npointer never moves.\n")
        c = ac.build_contract(spec, "s", "p")
        ev = [{"cycle": 1, "kind": "grant_present", "requester": 0},
              {"cycle": 2, "kind": "accept", "requester": 0},
              {"cycle": 5, "kind": "complete", "requester": 0}]
        t = ac.timeline(c, ev)
        self.assertEqual(t["events"][-1]["pointerPost"], ac.UNKNOWN)
        self.assertEqual(t["issues"], [])

    def test_negated_rule_sentences_are_not_asserted(self):
        spec = ("2 initiator\n### REQ-AWA-001 AW arbitration\nIDLE時のみAW要求を選択しない。\n\n"
                "### REQ-AWA-006 Fairness\ntransaction完了時にpointerを完了ownerの次へ更新しない。\n")
        c = ac.build_contract(spec, "s", "p")
        self.assertEqual(c["eligibility"]["rule"], ac.UNKNOWN)
        self.assertEqual(c["pointerUpdate"]["event"], ac.UNKNOWN)
        self.assertEqual(c["pointerUpdate"]["formula"], ac.UNKNOWN)

    def test_rule_phrase_in_other_sentence_does_not_assert_negated_one(self):
        spec = ("2 initiator\n### REQ-AWA-001 AW arbitration\nIDLE時のみAW要求を選択。受理前はownerを確定しない。\n\n"
                "### REQ-AWA-006 Fairness\ntransaction完了時に完了ownerの次へ更新する。\n")
        c = ac.build_contract(spec, "s", "p")
        self.assertEqual(c["eligibility"]["rule"], ac.IDLE_RULE)
        self.assertEqual(c["pointerUpdate"]["formula"], "pointerPost = owner + 1")

    def test_empty_requirement_body_gives_empty_text_not_error(self):
        spec = "2 initiator\n### REQ-AWA-001 AW\n\n### REQ-AWA-006 Fairness\n\n"
        c = ac.build_contract(spec, "s", "p")
        self.assertEqual(c["eligibility"]["text"], "")
        self.assertEqual(c["pointerUpdate"]["text"], "")
        self.assertEqual(c["pointerUpdate"]["formula"], ac.UNKNOWN)

    def test_polite_negated_sentences_stay_unknown(self):
        spec = ("2 initiator\n### REQ-AWA-001 AW arbitration\nIDLE時のみ選択するわけではありません。\n\n"
                "### REQ-AWA-006 Fairness\ntransaction完了時に完了ownerの次へ更新しません。\n")
        c = ac.build_contract(spec, "s", "p")
        self.assertEqual(c["eligibility"]["rule"], ac.UNKNOWN)
        self.assertEqual(c["pointerUpdate"]["formula"], ac.UNKNOWN)

    def test_state_not_named_in_spec_is_unknown_not_ineligible(self):
        table = ac.requester_table(self.c, [1, 0], "BOGUS")
        self.assertIsNone(table["rows"][0]["eligible"])
        self.assertEqual(table["selected"], ac.UNKNOWN)

    def test_requester_outside_table_is_an_issue_and_leaves_owner_unset(self):
        ev = [{"cycle": 1, "kind": "grant_present", "requester": -1},
              {"cycle": 2, "kind": "accept", "requester": -1},
              {"cycle": 3, "kind": "complete", "requester": -1}]
        t = ac.timeline(self.c, ev)
        self.assertEqual(len(t["issues"]), 3)
        self.assertIsNone(t["events"][-1]["owner"])
        self.assertEqual(t["events"][-1]["pointerPost"], ac.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
