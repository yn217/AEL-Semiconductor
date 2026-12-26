"""#381 / docs/53 §9.2 rules on small fixtures (D2D-D01..D05). Candidate contract."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import chiplet_contract as cc

REC = {e: dict(inflight="drop", creditReinit=True) for e in cc.EVENTS}
REC["retrain"]["acceptCondition"] = "training done and credits re-initialised"
GOOD = dict(endpoints=[dict(width=2, format="F1", creditUnit=64, laneMap=[0, 1]),
                       dict(width=2, format="F1", creditUnit=64, laneMap=[0, 1])],
            training=[dict(state="TRAIN", acceptAllowed=False), dict(state="ACTIVE", acceptAllowed=True)],
            recovery=REC, linkActive=True, acceptAllowed=True)


def codes(findings):
    return [f["code"] for f in findings]


def variant(**ends):
    link = copy.deepcopy(GOOD)
    for name, changes in ends.items():
        link["endpoints"][int(name[1])].update(changes)
    return link


class ChipletContract(unittest.TestCase):
    def test_invalid_width_and_training_declarations_never_pass(self):
        self.assertEqual(codes(cc.compare_endpoints(dict(endpoints=[
            dict(width=0, format="F", creditUnit=1, laneMap=[]),
            dict(width=0, format="F", creditUnit=1, laneMap=[])]))), ["WIDTH_INVALID"])
        self.assertEqual(codes(cc.compare_endpoints(dict(endpoints=[None, {}]))), ["ENDPOINTS_UNKNOWN"])
        self.assertEqual(codes(cc.check_training([None, dict(state="A", acceptAllowed=True),
                                                  dict(state="A", acceptAllowed=False)])),
                         ["TRAINING_RULE_UNKNOWN", "TRAINING_STATE_DUPLICATE"])

    def test_good_link_passes_without_standard_claim(self):
        r = cc.evaluate_link(GOOD)
        self.assertEqual((r["status"], r["findings"], r["standardConformance"], r["accept"]),
                         ("pass", [], "not_assessed", "allowed"))

    def test_d01_training_accept_rule_missing(self):
        link = copy.deepcopy(GOOD)
        del link["training"][0]["acceptAllowed"]
        self.assertEqual(codes(cc.check_training(link["training"])), ["TRAINING_ACCEPT_UNDEFINED"])
        self.assertEqual(cc.evaluate_link(link)["status"], "unknown")

    def test_d02_one_side_reset_inflight_undefined(self):
        link = copy.deepcopy(GOOD)
        del link["recovery"]["one_side_reset"]["inflight"]
        self.assertEqual(codes(cc.check_recovery(link["recovery"])), ["INFLIGHT_UNDEFINED"])

    def test_d03_lane_mapping_mismatch_and_width(self):
        self.assertEqual(codes(cc.compare_endpoints(variant(e1=dict(laneMap=[1, 0])))), ["LANE_MAP_MISMATCH"])
        self.assertIn("WIDTH_MISMATCH", codes(cc.compare_endpoints(variant(e1=dict(width=1, laneMap=[0])))))
        crossed = variant(e0=dict(laneMap=[1, 0]), e1=dict(laneMap=[1, 0]))
        self.assertEqual(cc.compare_endpoints(crossed), [])

    def test_d04_credit_unit_differs(self):
        r = cc.compare_endpoints(variant(e1=dict(creditUnit=32)))
        self.assertEqual(codes(r), ["CREDIT_UNIT_MISMATCH"])
        self.assertEqual(cc.evaluate_link(variant(e1=dict(creditUnit=32)))["status"], "fail")

    def test_d05_retrain_accept_condition_unconfirmed(self):
        link = copy.deepcopy(GOOD)
        del link["recovery"]["retrain"]["acceptCondition"]
        self.assertEqual(codes(cc.check_recovery(link["recovery"])), ["RETRAIN_ACCEPT_CONDITION_UNKNOWN"])

    def test_format_mismatch(self):
        self.assertEqual(codes(cc.compare_endpoints(variant(e0=dict(format="F2")))), ["FORMAT_MISMATCH"])

    def test_missing_facts_are_unknown_not_match(self):
        r = cc.compare_endpoints(dict(endpoints=[{}, {}]))
        self.assertEqual(codes(r), ["WIDTH_UNKNOWN", "FORMAT_UNKNOWN", "CREDIT_UNIT_UNKNOWN", "LANE_MAP_UNKNOWN"])
        self.assertEqual(codes(cc.compare_endpoints({})), ["ENDPOINTS_UNKNOWN"])
        self.assertEqual(codes(cc.check_training(None)), ["TRAINING_UNKNOWN"])
        self.assertEqual(len(cc.check_recovery(None)), len(cc.EVENTS))
        self.assertEqual(cc.evaluate_link({})["status"], "unknown")

    def test_zero_is_not_unknown(self):
        r = cc.compare_endpoints(variant(e0=dict(creditUnit=0), e1=dict(creditUnit=64)))
        self.assertEqual(codes(r), ["CREDIT_UNIT_MISMATCH"])

    def test_link_active_and_accept_are_separate(self):
        self.assertEqual(cc.accept_decision(True, False), "denied")
        self.assertEqual(cc.accept_decision(False, True), "denied")
        self.assertEqual(cc.accept_decision(True, None), "unknown")
        self.assertEqual(cc.accept_decision(None, None), "unknown")
        self.assertEqual(cc.accept_decision(True, True), "allowed")

    def test_credit_reinit_and_inflight_values(self):
        rec = copy.deepcopy(REC)
        rec["retry"]["creditReinit"] = None
        self.assertEqual(codes(cc.check_recovery(rec)), ["CREDIT_REINIT_UNDEFINED"])
        rec = copy.deepcopy(REC)
        rec["retry"]["inflight"] = "maybe"
        self.assertEqual(codes(cc.check_recovery(rec)), ["INFLIGHT_UNDEFINED"])

    def test_physical_checks_are_external(self):
        self.assertEqual(cc.physical_check("ber")["status"], "external")
        self.assertEqual(cc.physical_check("physical_timing")["status"], "external")
        with self.assertRaises(ValueError):
            cc.physical_check("eye")


if __name__ == "__main__":
    unittest.main()
