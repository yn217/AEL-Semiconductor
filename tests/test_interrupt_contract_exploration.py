from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interrupt_exploration import FAMILIES, SLOTS, build_plan, enumerate_candidates

DECLARED = dict(maskStage="pending", clearRule="declared", profileId="P1", snapshotId="S1")
SOURCES = [dict(id="B", triggerKind="level", **DECLARED), dict(id="A", triggerKind="edge", **DECLARED)]
APPROVAL = dict(reason="out of scope", sourceAnchorRefs=["SCOPE-1"], approvedBy="reviewer")


class InterruptExplorationTest(unittest.TestCase):
    def test_string_is_not_an_anchor_list(self):
        plan = self.rows(expectations=[dict(candidateId='event_mask:A', slot='irq', value='1', sourceAnchorRefs='A1')])
        self.assertEqual(plan['event_mask:A']['expectations']['irq']['state'], 'unknown')

    def rows(self, **kw):
        return {r["id"]: r for r in build_plan(SOURCES, **kw)}

    def test_all_families_enumerated(self):
        found = {c["family"] for c in enumerate_candidates(SOURCES)}
        self.assertEqual(found, set(FAMILIES))
        self.assertIn("multi_source:A+B", {c["id"] for c in enumerate_candidates(SOURCES)})

    def test_single_source_has_no_multi_source(self):
        self.assertNotIn("multi_source", {c["family"] for c in enumerate_candidates(SOURCES[:1])})

    def test_level_continuation_not_applicable_for_edge_and_unknown_for_missing(self):
        rows = {r["id"]: r for r in build_plan(SOURCES + [dict(id="C")])}
        self.assertEqual(rows["level_continuation:A"]["explorationState"], "not_applicable")
        self.assertEqual(rows["level_continuation:B"]["explorationState"], "unexplored")
        self.assertEqual(rows["level_continuation:C"]["explorationState"], "unknown")
        self.assertEqual(rows["event_mask:C"]["explorationState"], "unknown")

    def test_slots_are_separate_and_default_unknown(self):
        row = self.rows()["event_mask:A"]
        self.assertEqual(set(row["expectations"]), set(SLOTS))
        self.assertTrue(all(s["state"] == "unknown" for s in row["expectations"].values()))
        self.assertFalse(row["behaviorVerified"])

    def test_expectation_needs_value_and_anchor(self):
        items = [dict(candidateId="event_mask:A", slot="pending", value="1", sourceAnchorRefs=["a1"]),
                 dict(candidateId="event_mask:A", slot="irq", value="0", sourceAnchorRefs=[]),
                 dict(candidateId="event_mask:A", slot="cause", value=" ", sourceAnchorRefs=["a1"])]
        slots = self.rows(expectations=items)["event_mask:A"]["expectations"]
        self.assertEqual(slots["pending"]["state"], "defined")
        self.assertEqual(slots["irq"]["reason"], "missing_basis")
        self.assertEqual(slots["cause"]["reason"], "missing_value")
        self.assertEqual(slots["other_source_pending"]["state"], "unknown")

    def test_bad_expectation_targets_rejected(self):
        for item in (dict(candidateId="nope", slot="pending"), dict(candidateId="event_mask:A", slot="priority")):
            with self.assertRaises(ValueError):
                build_plan(SOURCES, expectations=[item])
        dup = dict(candidateId="event_mask:A", slot="irq", value="0", sourceAnchorRefs=["a"])
        with self.assertRaises(ValueError):
            build_plan(SOURCES, expectations=[dup, dup])

    def test_unexplored_excluded_not_applicable_are_distinct(self):
        rows = self.rows(explored=["event_clear:A"], excluded={"event_clear:B": APPROVAL})
        self.assertEqual(rows["event_clear:A"]["explorationState"], "explored")
        self.assertEqual(rows["event_clear:B"]["explorationState"], "excluded")
        self.assertEqual(rows["event_mask:A"]["explorationState"], "unexplored")
        self.assertEqual(rows["level_continuation:A"]["explorationState"], "not_applicable")

    def test_exclusion_errors(self):
        with self.assertRaises(ValueError):
            build_plan(SOURCES, excluded={"event_mask:A": dict(APPROVAL, reason=" ")})
        with self.assertRaises(ValueError):
            build_plan(SOURCES, excluded={"event_mask:A": "out of scope"})
        with self.assertRaises(ValueError):
            build_plan(SOURCES, excluded={"event_mask:A": dict(APPROVAL, sourceAnchorRefs=[])})
        with self.assertRaises(ValueError):
            build_plan(SOURCES, excluded={"event_mask:A": dict(APPROVAL, approvedBy="")})
        with self.assertRaises(ValueError):
            build_plan(SOURCES, excluded={"event_mask:A": APPROVAL}, explored=["event_mask:A"])
        with self.assertRaises(ValueError):
            build_plan(SOURCES, explored=["ghost"])

    def test_obligation_mapping(self):
        rows = self.rows(obligation_map={"event_mask:A": "OB-1", "event_mask:B": "OB-X"}, known_obligations=["OB-1"])
        self.assertEqual((rows["event_mask:A"]["obligationLink"], rows["event_mask:A"]["obligationId"]), ("mapped", "OB-1"))
        self.assertEqual((rows["event_mask:B"]["obligationLink"], rows["event_mask:B"]["obligationId"]), ("dangling", None))
        self.assertEqual(rows["event_clear:A"]["obligationLink"], "unmapped")
        with self.assertRaises(ValueError):
            build_plan(SOURCES, obligation_map={"ghost": "OB-1"})

    def test_registration_carries_profile_and_snapshot(self):
        row = self.rows(profile="P1", snapshot="S1")["reset_event:A"]
        self.assertEqual((row["registry"], row["profile"], row["snapshot"]), ("33-35", "P1", "S1"))

    def test_invalid_or_duplicate_source_ids(self):
        with self.assertRaises(ValueError):
            enumerate_candidates([dict(id="A"), dict(id="A")])
        with self.assertRaises(ValueError):
            enumerate_candidates([dict(id="bad id")])
        with self.assertRaises(ValueError):
            enumerate_candidates(["A"])

    def test_missing_mask_or_clear_declaration_is_unknown(self):
        rows = {r["id"]: r for r in build_plan([dict(id="A", triggerKind="edge", clearRule="declared")])}
        self.assertEqual(rows["event_mask:A"]["explorationState"], "unknown")
        self.assertEqual(rows["event_clear:A"]["explorationState"], "unexplored")
        self.assertEqual(rows["reset_event:A"]["explorationState"], "unexplored")

    def test_blank_clear_rule_is_undeclared(self):
        rows = {r["id"]: r for r in build_plan([dict(id="A", triggerKind="edge", maskStage="pending", clearRule="  ")])}
        self.assertEqual(rows["event_clear:A"]["explorationState"], "unknown")
        self.assertEqual(rows["event_mask:A"]["explorationState"], "unexplored")

    def test_multi_source_needs_both_triggers_declared(self):
        rows = {r["id"]: r for r in build_plan(SOURCES + [dict(id="C", **DECLARED)])}
        self.assertEqual(rows["multi_source:A+C"]["explorationState"], "unknown")
        self.assertEqual(rows["multi_source:A+B"]["explorationState"], "unexplored")

    def test_source_from_other_profile_or_snapshot_is_not_unexplored(self):
        foreign = [dict(id="A", triggerKind="edge", **DECLARED),
                   dict(id="Z", triggerKind="edge", maskStage="pending", clearRule="declared", profileId="P2", snapshotId="S9")]
        rows = {r["id"]: r for r in build_plan(foreign, profile="P1", snapshot="S1")}
        self.assertEqual(rows["event_mask:Z"]["explorationState"], "unknown")
        self.assertEqual(rows["event_mask:Z"]["sourceBinding"], "mismatch")
        self.assertEqual(rows["event_mask:A"]["explorationState"], "unexplored")

    def test_reachability_is_separate_and_validated(self):
        rows = self.rows(reachability={"event_mask:A": "reachable"})
        self.assertEqual(rows["event_mask:A"]["reachability"], "reachable")
        self.assertEqual(rows["event_mask:A"]["explorationState"], "unexplored")
        self.assertEqual(rows["event_mask:B"]["reachability"], "unknown")
        with self.assertRaises(ValueError):
            build_plan(SOURCES, reachability={"event_mask:A": "maybe"})

    def test_unknown_candidates_register_as_undetermined(self):
        from decision_table import interrupt_candidate_rows
        rows, regs = interrupt_candidate_rows("T1", "P1", build_plan(SOURCES + [dict(id="C", **DECLARED)]))
        self.assertIn("multi_source:A+C", regs)
        row = next(r for r in rows if r["candidateId"] == "multi_source:A+C")
        self.assertEqual((row["specificationState"], row["verified"]), ("unknown", False))


class EvidenceBindingAndRegistrationTest(unittest.TestCase):
    def state(self, explored, **kw):
        return {r["id"]: r for r in build_plan(SOURCES, explored=explored, **kw)}["event_mask:A"]["explorationState"]

    def test_evidence_bound_to_snapshot_and_profile(self):
        good = {"event_mask:A": dict(snapshot="S1", profile="P1")}
        self.assertEqual(self.state(good, snapshot="S1", profile="P1"), "explored")
        self.assertEqual(self.state(good, snapshot="S2", profile="P1"), "stale_evidence")
        self.assertEqual(self.state(good, snapshot="S1", profile="P2"), "stale_evidence")

    def test_unbound_evidence_is_stale_when_plan_names_snapshot_or_profile(self):
        self.assertEqual(self.state(["event_mask:A"], snapshot="S1"), "stale_evidence")
        self.assertEqual(self.state(["event_mask:A"], profile="P1"), "stale_evidence")
        self.assertEqual(self.state({"event_mask:A": "junk"}, snapshot="S1"), "stale_evidence")
        self.assertEqual(self.state(["event_mask:A"]), "explored")

    def test_expectation_on_other_profile_or_snapshot_source_is_unknown(self):
        foreign = SOURCES + [dict(id="Z", triggerKind="edge", maskStage="pending", clearRule="declared", profileId="P2", snapshotId="S9")]
        item = dict(candidateId="event_mask:Z", slot="irq", value="1", sourceAnchorRefs=["a1"])
        slot = {r["id"]: r for r in build_plan(foreign, profile="P1", snapshot="S1", expectations=[item])}["event_mask:Z"]["expectations"]["irq"]
        self.assertEqual((slot["state"], slot["reason"]), ("unknown", "source_mismatch"))
        matched = dict(item, candidateId="event_mask:A")
        slot = {r["id"]: r for r in build_plan(foreign, profile="P1", snapshot="S1", expectations=[matched])}["event_mask:A"]["expectations"]["irq"]
        self.assertEqual(slot["state"], "defined")

    def test_exclusion_from_other_snapshot_is_stale_and_bad_binding_rejected(self):
        def state(approval):
            rows = {r["id"]: r for r in build_plan(SOURCES, excluded={"event_clear:B": approval}, snapshot="S1", profile="P1")}
            return rows["event_clear:B"]["explorationState"]
        self.assertEqual(state(dict(APPROVAL, snapshot="S0")), "stale_evidence")
        self.assertEqual(state(dict(APPROVAL, snapshot="S1", profile="P1")), "excluded")
        with self.assertRaises(ValueError):
            build_plan(SOURCES, excluded={"event_clear:B": dict(APPROVAL, snapshot=1)})

    def test_non_string_source_binding_rejected(self):
        with self.assertRaises(ValueError):
            enumerate_candidates([dict(id="A", snapshotId=1)])

    def test_registers_unexplored_and_stale_in_decision_table_and_maps_obligations(self):
        from decision_table import interrupt_candidate_rows
        from coverage_report import map_interrupt_candidates_to_obligations
        plan = build_plan(SOURCES, explored={"event_mask:A": dict(snapshot="S0", profile="P1"),
                                             "event_mask:B": dict(snapshot="S1", profile="P1")},
                          excluded={"event_clear:A": APPROVAL}, snapshot="S1", profile="P1")
        rows, regs = interrupt_candidate_rows("T1", "P1", plan)
        self.assertIn("event_mask:A", regs)
        self.assertNotIn("event_mask:B", regs)
        self.assertNotIn("event_clear:A", regs)
        self.assertNotIn("level_continuation:A", regs)
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertTrue(all(r["verified"] is False and r["specificationState"] == "unknown" for r in rows))
        result = map_interrupt_candidates_to_obligations(regs, {"event_mask:A": ["OB-1"]}, {"OB-1"})
        states = {r["candidateId"]: r["obligationState"] for r in result["rows"]}
        self.assertEqual(states["event_mask:A"], "mapped")
        self.assertEqual(states["event_clear:B"], "unmapped")
        self.assertEqual((result["counts"]["evaluated"], result["counts"]["passed"]), (0, 0))
        dangling = map_interrupt_candidates_to_obligations(regs, {"event_mask:A": ["OB-1"]}, set())
        self.assertEqual(dangling["counts"]["mapped"], 0)
        with self.assertRaises(ValueError):
            map_interrupt_candidates_to_obligations(regs, {"event_mask:B": ["OB-1"]}, {"OB-1"})


if __name__ == "__main__":
    unittest.main()
