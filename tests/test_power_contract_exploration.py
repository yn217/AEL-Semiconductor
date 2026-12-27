from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from power_exploration import register, enumerate_candidates


def contract():
    return dict(snapshot="S1", profile="P1",
        states=[dict(id="ON", kind="on"), dict(id="OFF", kind="off"), dict(id="RET", kind="retention")],
        transitions=[dict(id="T1", **{"from": "ON", "to": "OFF"})],
        isolations=[dict(id="ISO1", outputRefs=["o_valid"])],
        retentions=[dict(id="R1", saveEvent="save", restoreEvent="restore")],
        domains=[dict(id="PD1", stateRefs=["ON", "OFF", "RET"], transitionRefs=["T1"],
                      retentionRefs=["R1"], isolationRefs=["ISO1"],
                      operations=dict(requests=["req"], wake=["wk"], reset=["rst"],
                                      write=["wr"], accept=["acc"]))])


def by_cat(result):
    out = {}
    for c in result["candidates"]:
        out.setdefault(c["category"], []).append(c)
    return out


class PowerExplorationTest(unittest.TestCase):
    def test_excessive_cross_product_is_rejected_before_allocation(self):
        from unittest.mock import patch
        import power_exploration as pe
        with patch.object(pe, 'MAX_CANDIDATES', 3):
            with self.assertRaisesRegex(ValueError, 'Candidate limit'):
                pe._pairs('D', 'wake_x_reset', (['a', 'b'], None), (['x', 'y'], None), {})

    def test_all_categories_enumerated(self):
        cats = by_cat(register(contract()))
        self.assertEqual(set(cats), {"state", "request_x_power_down", "wake_x_reset", "save_x_write",
                                     "restore_x_accept", "isolation_x_boundary_output"})
        self.assertEqual({c["kind"] for c in cats["state"]}, {"on", "off", "retention", "transition"})
        self.assertTrue(all(c["status"] == "unexplored" for c in cats["wake_x_reset"]))

    def test_undefined_is_unknown_not_filled_in(self):
        c = contract()
        del c["domains"][0]["operations"]["reset"]
        cand = by_cat(register(c))["wake_x_reset"]
        self.assertEqual([(x["status"], x["missing"]) for x in cand], [("unknown", ["undefined:reset"])])
        c = contract()
        c["states"][0]["kind"] = None
        self.assertIn("unknown", {x["status"] for x in by_cat(register(c))["state"]})

    def test_empty_needs_anchored_exclusion_for_not_applicable(self):
        c = contract()
        c["domains"][0]["operations"]["write"] = []
        self.assertEqual(by_cat(register(c))["save_x_write"][0]["status"], "unknown")
        c["exclusions"] = [dict(domainId="PD1", category="save_x_write", reason="no write port", anchorRefs=["A1"])]
        self.assertEqual(by_cat(register(c))["save_x_write"][0]["status"], "not_applicable")
        c["exclusions"][0]["anchorRefs"] = []
        with self.assertRaises(ValueError):
            register(c)

    def test_exclusion_does_not_hide_undefined(self):
        c = contract()
        del c["domains"][0]["operations"]["write"]
        c["exclusions"] = [dict(domainId="PD1", category="save_x_write", reason="x", anchorRefs=["A1"])]
        self.assertEqual(by_cat(register(c))["save_x_write"][0]["status"], "unknown")

    def test_obligation_links_explicit_only(self):
        r = register(contract(), ["OB1"])
        self.assertTrue(all(c.get("unmappedObligation") for c in r["candidates"] if c["status"] == "unexplored"))
        cid = by_cat(r)["wake_x_reset"][0]["id"]
        r = register(contract(), ["OB1"], {cid: ["OB1"]})
        mapped = [c for c in r["candidates"] if c["id"] == cid][0]
        self.assertEqual(mapped["obligationRefs"], ["OB1"])
        self.assertNotIn("unmappedObligation", mapped)
        with self.assertRaises(ValueError):
            register(contract(), ["OB1"], {cid: ["NOPE"]})
        with self.assertRaises(ValueError):
            register(contract(), ["OB1"], {"PWRX:missing": ["OB1"]})

    def test_explored_and_stale_by_snapshot_or_profile(self):
        cid = by_cat(register(contract()))["wake_x_reset"][0]["id"]
        for snap, prof, expected in (("S1", "P1", "explored"), ("S0", "P1", "stale"), ("S1", "P0", "stale")):
            c = contract()
            c["explored"] = {cid: dict(snapshot=snap, profile=prof)}
            r = register(c)
            self.assertEqual([x for x in r["candidates"] if x["id"] == cid][0]["status"], expected)
            self.assertFalse(r["complete"])

    def test_invalid_references_rejected(self):
        for mutate in (lambda c: c["states"][0].update(kind="sleep"),
                       lambda c: c["transitions"][0].update(to="NOPE"),
                       lambda c: c["domains"][0]["isolationRefs"].append("X"),
                       lambda c: c["domains"][0]["retentionRefs"].append("X"),
                       lambda c: c["domains"].append(deepcopy(c["domains"][0]))):
            c = contract()
            mutate(c)
            with self.assertRaises(ValueError):
                enumerate_candidates(c)

    def test_no_power_down_transition_is_unknown(self):
        c = contract()
        c["domains"][0]["transitionRefs"] = []
        self.assertEqual(by_cat(register(c))["request_x_power_down"][0]["status"], "unknown")

    def test_empty_state_and_isolation_refs_unknown_unless_anchored_exclusion(self):
        c = contract()
        c["domains"][0].update(stateRefs=[], transitionRefs=[], isolationRefs=[])
        cats = by_cat(register(c))
        self.assertEqual([(x["status"], x["missing"]) for x in cats["state"]], [("unknown", ["empty:stateRefs"])])
        self.assertEqual(cats["isolation_x_boundary_output"][0]["status"], "unknown")
        c["exclusions"] = [dict(domainId="PD1", category="state", reason="no states", anchorRefs=["A1"]),
                           dict(domainId="PD1", category="isolation_x_boundary_output",
                                reason="no isolation", anchorRefs=["A1"])]
        cats = by_cat(register(c))
        self.assertEqual(cats["state"][0]["status"], "not_applicable")
        self.assertEqual(cats["isolation_x_boundary_output"][0]["status"], "not_applicable")

    def test_retention_missing_event_is_unknown_not_dropped(self):
        c = contract()
        c["retentions"].append(dict(id="R2", saveEvent="save2"))
        c["domains"][0]["retentionRefs"] = ["R1", "R2"]
        restore = by_cat(register(c))["restore_x_accept"]
        unknown = [x for x in restore if x["status"] == "unknown"]
        self.assertEqual([(x["refs"], x["missing"]) for x in unknown], [(["R2"], ["undefined:restoreEvent"])])
        self.assertTrue(any("R1" in x["refs"] and x["status"] == "unexplored" for x in restore))

    def test_fact_status_unknown_is_treated_as_undefined(self):
        c = contract()
        c["domains"][0]["operations"]["reset"] = {"status": "unknown"}
        c["states"][0]["kind"] = {"status": "unknown"}
        cats = by_cat(register(c))
        self.assertEqual([(x["status"], x["missing"]) for x in cats["wake_x_reset"]], [("unknown", ["undefined:reset"])])
        self.assertIn(("unknown", ["undefined:kind"]), [(x["status"], x.get("missing")) for x in cats["state"]])


class RegistrationTest(unittest.TestCase):
    def test_registers_unexplored_and_stale_and_maps_obligations(self):
        from decision_table import power_candidate_rows
        from coverage_report import map_power_candidates_to_obligations
        wake =by_cat(register(contract()))["wake_x_reset"][0]["id"]
        c = contract()
        c["explored"] = {wake: dict(snapshot="S0", profile="P1")}
        cands = register(c)["candidates"]
        rows, regs = power_candidate_rows("T1", "P1", cands)
        self.assertIn(wake, regs)
        statuses = {x["id"]: x["status"] for x in cands}
        self.assertEqual(statuses[wake], "stale")
        self.assertEqual(set(regs), {i for i, s in statuses.items() if s in ("unexplored", "stale")})
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertTrue(all(r["verified"] is False and r["specificationState"] == "unknown" for r in rows))
        result = map_power_candidates_to_obligations(regs, {wake: ["OB-1"]}, {"OB-1"})
        states = {r["candidateId"]: r["obligationState"] for r in result["rows"]}
        self.assertEqual(states[wake], "mapped")
        self.assertEqual(sum(1 for s in states.values() if s == "unmapped"), len(regs) - 1)
        self.assertEqual((result["counts"]["evaluated"], result["counts"]["passed"]), (0, 0))

    def test_unknown_explored_and_not_applicable_not_registered(self):
        from decision_table import power_candidate_rows
        c = contract()
        del c["domains"][0]["operations"]["reset"]
        c["domains"][0]["operations"]["write"] = []
        c["exclusions"] = [dict(domainId="PD1", category="save_x_write", reason="no write", anchorRefs=["A1"])]
        wake_ok = by_cat(register(contract()))["isolation_x_boundary_output"][0]["id"]
        c["explored"] = {wake_ok: dict(snapshot="S1", profile="P1")}
        cands = register(c)["candidates"]
        _, regs = power_candidate_rows("T1", "P1", cands)
        skipped = {x["status"] for x in cands if x["id"] not in regs}
        self.assertEqual(skipped, {"unknown", "not_applicable", "explored"})

    def test_dangling_and_unregistered_mapping(self):
        from decision_table import power_candidate_rows
        from coverage_report import map_power_candidates_to_obligations
        cands = register(contract())["candidates"]
        _, regs = power_candidate_rows("T1", "P1", cands)
        cid = next(iter(regs))
        self.assertEqual(map_power_candidates_to_obligations(regs, {cid: ["OB-1"]}, set())["counts"]["mapped"], 0)
        with self.assertRaises(ValueError):
            map_power_candidates_to_obligations(regs, {"PWRX:none": ["OB-1"]}, {"OB-1"})


if __name__ == "__main__":
    unittest.main()
