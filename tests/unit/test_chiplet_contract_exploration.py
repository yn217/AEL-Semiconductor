from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chiplet_exploration import AXES, explore

ALL = sorted({f for facts in AXES.values() for f in facts})
P = dict(profileId="P1", snapshotId="S1")


def contract(defined=ALL, undefined=(), link="L1"):
    return dict(P, links=[dict(id=link, defined=list(defined), undefined=list(undefined))])


def states(report):
    return {r["axis"]: r for r in report["rows"]}


class ChipletExplorationTest(unittest.TestCase):
    def test_registered_and_excluded_axis_is_unresolved(self):
        key = "L1/degraded_width"
        report = explore(contract(), [], {key: dict(P, caseRefs=["C1"])},
                         {key: dict(reason="excluded", sourceAnchorRefs=["A1"])})
        self.assertEqual(states(report)["degraded_width"]["reasons"], ["registration_exclusion_conflict"])
        with self.assertRaises(ValueError):
            explore(contract(), [], {"L2/degraded_width": dict(P, caseRefs=["C1"])})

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


class ChipletRegistryIntegrationTest(unittest.TestCase):
    def _model(self):
        from types import SimpleNamespace
        return SimpleNamespace(profile="P1", by_kind={"VerificationObligation": [
            dict(id="OB1", profileId="P1"), dict(id="OB2", profileId="P1"), dict(id="OB3", profileId="other")]})

    def _report(self):
        reg = {"L1/retry_x_credit_return": dict(P, caseRefs=["C1", "C2"], obligationRefs=["OB1"]),
               "L1/degraded_width": dict(P, caseRefs=["C3"], obligationRefs=[])}
        c = contract(defined=[f for f in ALL if f != "wake"], undefined=["wake"])
        return explore(c, ["OB1", "OB2"], reg,
                       {"L1/one_side_reset_x_in_flight": dict(reason="single die", sourceAnchorRefs=["A1"])})

    def test_register_and_map_to_09(self):
        from interaction_cases import register_chiplet_candidates
        from coverage_report import map_chiplet_candidates
        reg = register_chiplet_candidates(self._report(), "P1", "S1")
        self.assertEqual(reg["rejected"], [])
        self.assertFalse(reg["behaviorVerified"])
        by = {c["id"]: c for c in reg["registered"]}
        self.assertEqual(len(by), 7)
        self.assertTrue(all(c["reviewState"] == "candidate" for c in by.values()))
        self.assertEqual(by["CHIPLET-L1/power_down_x_wake"]["explorationState"], "unknown")
        self.assertEqual(by["CHIPLET-L1/training_x_request"]["explorationState"], "unexplored")
        res = map_chiplet_candidates(self._model(), reg["registered"])
        self.assertEqual(res["mapped"], {"C1": ["OB1"], "C2": ["OB1"]})
        self.assertIn("C3", res["unmapped"])
        self.assertIn("CHIPLET-L1/training_x_request", res["unmapped"])
        self.assertEqual(res["unknown"], ["CHIPLET-L1/power_down_x_wake"])
        self.assertEqual(res["outOfScope"], ["CHIPLET-L1/one_side_reset_x_in_flight"])
        self.assertEqual(res["obligationsWithoutCandidate"], ["OB2"])

    def test_obligation_of_other_profile_is_dangling(self):
        from interaction_cases import register_chiplet_candidates
        from coverage_report import map_chiplet_candidates
        reg = {"L1/degraded_width": dict(P, caseRefs=["C3"], obligationRefs=["OB3"])}
        report = explore(contract(), ["OB3"], reg)
        res = map_chiplet_candidates(self._model(), register_chiplet_candidates(report, "P1")["registered"])
        self.assertEqual(res["danglingRefs"], {"C3": ["OB3"]})
        self.assertEqual(res["mapped"], {})

    def test_profile_and_snapshot_differences_are_rejected(self):
        from interaction_cases import register_chiplet_candidates
        report = self._report()
        for args, reason in ((("other", "S1"), "profile_mismatch"), (("P1", "S2"), "version_mismatch")):
            out = register_chiplet_candidates(report, *args)
            self.assertEqual(out["registered"], [])
            self.assertEqual(out["rejected"][0]["reason"], reason)

    def test_duplicate_case_id_is_rejected(self):
        from interaction_cases import register_chiplet_candidates
        reg = {"L1/degraded_width": dict(P, caseRefs=["C1"], obligationRefs=[]),
               "L1/retry_x_credit_return": dict(P, caseRefs=["C1"], obligationRefs=[])}
        with self.assertRaises(ValueError):
            register_chiplet_candidates(explore(contract(), [], reg), "P1")


if __name__ == "__main__":
    unittest.main()
