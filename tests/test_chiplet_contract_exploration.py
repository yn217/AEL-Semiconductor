from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chiplet_exploration import AXES, explore

ALL = sorted({f for facts in AXES.values() for f in facts})
P = dict(profileId="P1", snapshotId="S1")


def contract(defined=ALL, undefined=(), link="L1"):
    return dict(P, links=[dict(id=link, defined=list(defined), undefined=list(undefined))])


def states(report):
    return {r["axis"]: r for r in report["rows"]}


class ChipletExplorationTest(unittest.TestCase):
    def test_six_axes_unexplored_by_default(self):
        report = explore(contract(), [])
        self.assertEqual(len(report["rows"]), 6)
        self.assertEqual({r["state"] for r in report["rows"]}, {"unexplored"})
        self.assertFalse(report["complete"])

    def test_registered_and_mapped_to_obligation(self):
        reg = {"L1/retry_x_credit_return": dict(P, caseRefs=["C1"], obligationRefs=["O1"])}
        row = states(explore(contract(), ["O1"], reg))["retry_x_credit_return"]
        self.assertEqual((row["state"], row["obligationMapping"]), ("registered", "mapped"))

    def test_unmapped_or_unknown_obligation_is_reported(self):
        for refs in ([], ["NOPE"]):
            reg = {"L1/degraded_width": dict(P, caseRefs=["C1"], obligationRefs=refs)}
            report = explore(contract(), ["O1"], reg)
            self.assertEqual(states(report)["degraded_width"]["obligationMapping"], "unmapped")
            self.assertEqual(report["unmappedRegistered"], ["L1/degraded_width"])

    def test_missing_fact_is_unknown_not_excluded(self):
        row = states(explore(contract(defined=[f for f in ALL if f != "wake"], undefined=["wake"]), []))["power_down_x_wake"]
        self.assertEqual(row["state"], "unknown")
        self.assertEqual(row["reasons"], ["undefined_fact:wake"])
        row = states(explore(contract(defined=[]), []))["training_x_request"]
        self.assertEqual(row["reasons"][0], "undeclared_fact:training")

    def test_out_of_scope_requires_reason_and_anchor(self):
        key = "L1/power_down_x_wake"
        ok = explore(contract(), [], exclusions={key: dict(reason="no power states", sourceAnchorRefs=["A1"])})
        self.assertEqual(states(ok)["power_down_x_wake"]["state"], "out_of_scope")
        for bad in (dict(reason="x", sourceAnchorRefs=[]), dict(sourceAnchorRefs=["A1"])):
            row = states(explore(contract(), [], exclusions={key: bad}))["power_down_x_wake"]
            self.assertEqual(row["state"], "unknown")

    def test_stale_registration_after_snapshot_or_profile_change(self):
        for change in (dict(snapshotId="S0"), dict(profileId="P0")):
            reg = {"L1/degraded_width": dict(P, caseRefs=["C1"], obligationRefs=["O1"], **change)}
            row = states(explore(contract(), ["O1"], reg))["degraded_width"]
            self.assertEqual((row["state"], row["reasons"]), ("unexplored", ["stale_registration"]))

    def test_registration_without_cases_is_not_registered(self):
        reg = {"L1/degraded_width": dict(P, caseRefs=[], obligationRefs=["O1"])}
        self.assertEqual(states(explore(contract(), ["O1"], reg))["degraded_width"]["state"], "unexplored")

    def test_invalid_input_rejected(self):
        with self.assertRaises(ValueError):
            explore(dict(profileId="P1", links=[]), [])
        with self.assertRaises(ValueError):
            explore(dict(P, links=[dict(id="L1"), dict(id="L1")]), [])
        with self.assertRaises(ValueError):
            explore(contract(undefined=["wake"]), [])


if __name__ == "__main__":
    unittest.main()
