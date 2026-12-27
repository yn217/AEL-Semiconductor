import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from arbitration_exploration import IDS, explore, summary

S, P = "snap1", "default"


def row(rows, cid):
    return next(r for r in rows if r["id"] == cid)


class ArbitrationExplorationTest(unittest.TestCase):
    def test_missing_context_is_rejected(self):
        for snapshot, profile in ((None, 'P'), ('S', None), ('', 'P')):
            with self.assertRaises(ValueError):
                explore(snapshot, profile)

    def test_all_spec_dimensions_listed_unexplored(self):
        rows = explore(S, P)
        self.assertEqual([r["id"] for r in rows], list(IDS))
        self.assertEqual(len(rows), 9)
        self.assertTrue(all(r["state"] == "unexplored" and not r["verified"] for r in rows))
        self.assertEqual(summary(rows)["byState"]["unexplored"], 9)

    def test_na_distinct_from_unexplored(self):
        rows = explore(S, P, {"reset": dict(state="not_applicable", basis="REQ-AWA-007 scope",
                                            snapshotId=S, profileId=P)})
        counts = summary(rows)["byState"]
        self.assertEqual((counts["not_applicable"], counts["unexplored"]), (1, 8))

    def test_na_without_basis_is_unknown(self):
        for basis in (None, "  "):
            rows = explore(S, P, {"lock": dict(state="not_applicable", basis=basis,
                                               snapshotId=S, profileId=P)})
            self.assertEqual(row(rows, "lock")["state"], "unknown")

    def test_snapshot_or_profile_change_is_stale(self):
        entry = dict(state="explored", basis="manual", snapshotId="old", profileId=P)
        self.assertEqual(row(explore(S, P, {"pointer": entry}), "pointer")["state"], "stale")
        entry.update(snapshotId=S, profileId="other")
        self.assertEqual(row(explore(S, P, {"pointer": entry}), "pointer")["state"], "stale")

    def test_obligation_mapping_and_unmapped(self):
        rows = explore(S, P, obligations={"grant_present_x_stall": ["OB-1"]})
        self.assertEqual(row(rows, "grant_present_x_stall")["obligationStatus"], "mapped")
        self.assertEqual(row(rows, "ready")["obligationStatus"], "unmapped")
        self.assertEqual(len(summary(rows)["unmappedObligations"]), 8)

    def test_invalid_inputs_rejected(self):
        with self.assertRaises(ValueError):
            explore(S, P, {"nope": dict(state="explored")})
        with self.assertRaises(ValueError):
            explore(S, P, {"lock": dict(state="passed")})
        with self.assertRaises(ValueError):
            explore(S, P, obligations={"lock": ["bad id"]})
        with self.assertRaises(ValueError):
            explore(S, P, obligations={"unknown": []})


OB_DIR = Path(__file__).resolve().parents[2] / "examples" / "axi_write_arbiter" / ".sael" / "obligations"


def real_obligations():
    return [json.loads(p.read_text(encoding="utf8")) for p in sorted(OB_DIR.glob("*.json"))]


class RegistrationTest(unittest.TestCase):
    def test_decision_and_interaction_split_registered(self):
        from decision_table import arbitration_candidate_rows
        from interaction_cases import arbitration_interaction_candidates
        rows = explore(S, P, {"lock": dict(state="explored", basis="manual", snapshotId=S, profileId=P),
                              "reset": dict(state="not_applicable", basis="REQ-AWA-007", snapshotId=S, profileId=P),
                              "ready": dict(state="explored", basis=" ", snapshotId=S, profileId=P),
                              "pointer": dict(state="explored", basis="m", snapshotId="old", profileId=P)})
        dec, dreg = arbitration_candidate_rows("T1", P, rows)
        inter, ireg = arbitration_interaction_candidates("T1", P, rows)
        self.assertEqual(set(dreg), {"request_bitmask", "pointer"})
        self.assertEqual(set(ireg), {"withdraw", "grant_present_x_stall", "last_beat_accept_x_new_request", "lock_x_error"})
        self.assertFalse(set(dreg) & set(ireg))
        self.assertEqual(len({r["id"] for r in dec}), len(dec))
        self.assertTrue(all(r["verified"] is False and r["specificationState"] == "unknown" for r in dec))
        self.assertTrue(all(c["behaviorVerified"] is False and c["timing"] == "unknown" for c in inter))

    def test_registration_ids_depend_on_table_and_profile(self):
        from decision_table import arbitration_candidate_rows
        rows = explore(S, P)
        a = arbitration_candidate_rows("T1", P, rows)[1]
        self.assertNotEqual(a, arbitration_candidate_rows("T2", P, rows)[1])
        self.assertNotEqual(a, arbitration_candidate_rows("T1", "other", rows)[1])


class RealObligationMappingTest(unittest.TestCase):
    def setUp(self):
        from decision_table import arbitration_candidate_rows
        from interaction_cases import arbitration_interaction_candidates
        rows = explore(S, P)
        self.regs = {**arbitration_candidate_rows("T1", P, rows)[1],
                     **arbitration_interaction_candidates("T1", P, rows)[1]}
        self.obs = real_obligations()

    def test_maps_to_real_09_obligations_and_leaves_rest_unmapped(self):
        from coverage_report import map_arbitration_candidates_to_obligations as m
        result = m(self.regs, {"request_bitmask": ["OB-AWA-01"], "grant_present_x_stall": ["OB-AWA-02"],
                               "reset": ["OB-AWA-08"]}, self.obs, P)
        states = {r["candidateId"]: r["obligationState"] for r in result["rows"]}
        self.assertEqual({k for k, v in states.items() if v == "mapped"},
                         {"request_bitmask", "reset", "grant_present_x_stall"})
        self.assertEqual(result["counts"]["mapped"], 3)
        self.assertEqual(result["counts"]["unmapped"], 6)
        self.assertEqual((result["counts"]["evaluated"], result["counts"]["passed"]), (0, 0))

    def test_unknown_other_profile_and_deprecated_obligations_stay_unmapped(self):
        from coverage_report import map_arbitration_candidates_to_obligations as m
        self.assertEqual(m(self.regs, {"lock": ["OB-AWA-99"]}, self.obs, P)["counts"]["mapped"], 0)
        self.assertEqual(m(self.regs, {"lock": ["OB-AWA-01"]}, self.obs, "other")["counts"]["mapped"], 0)
        dep = [dict(o, lifecycle="deprecated") for o in self.obs]
        self.assertEqual(m(self.regs, {"lock": ["OB-AWA-01"]}, dep, P)["counts"]["mapped"], 0)
        with self.assertRaises(ValueError):
            m(self.regs, {"nope": ["OB-AWA-01"]}, self.obs, P)


class UnknownNotGuessedTest(unittest.TestCase):
    def test_fairness_missing_fields_are_unknown(self):
        from arbitration_contract import judge_fairness
        full = dict(bound=8, unit="cycle", scope="arb0", assumptions=["a"])
        self.assertEqual(judge_fairness(full, finite_run_only=True)["status"], "not_refuted_in_trace")
        for key in full:
            self.assertEqual(judge_fairness({k: v for k, v in full.items() if k != key})["status"], "unknown", key)
        self.assertEqual(judge_fairness(dict(full, bound={"state": "unknown"}))["status"], "unknown")
        self.assertEqual(judge_fairness(dict(full, assumptions=[]))["missing"], ["assumptions"])

    def test_classify_precedence_and_missing_evidence(self):
        from arbitration_contract import classify
        self.assertEqual(classify({"defined": False, "applicable": False})["status"], "not_applicable")
        self.assertEqual(classify({})["status"], "unjudged")
        self.assertEqual(classify({"defined": True, "evaluated": True})["status"], "judged")

    def test_current_status_boundaries(self):
        from arbitration_contract import current_status
        self.assertEqual(current_status({"status": "pass"}, "p", "s"), "unknown")
        self.assertEqual(current_status({"status": "fail", "profile": "p", "snapshot": "s"}, "p", "s"), "fail")


if __name__ == "__main__":
    unittest.main()
