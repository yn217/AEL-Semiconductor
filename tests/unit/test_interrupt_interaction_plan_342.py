"""#342 bounded 33–35 registration for docs/45 §9.3."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.interrupt_exploration import event_interaction_vectors
from sael.analysis.interrupt_interaction_plan import plan_interrupt_interactions

SOURCE = dict(id="A", triggerKind="level", maskStage="notify_gate", clearRule="declared",
              profileId="P1", snapshotId="S1")
OTHER = dict(SOURCE, id="B", triggerKind="edge")


class InterruptInteractionPlanTests(unittest.TestCase):
    def test_vector_slots_require_current_anchored_basis(self):
        vid = event_interaction_vectors(SOURCE, profile="P1", snapshot="S1")[0]["id"]
        entry = dict(vectorId=vid, slot="pending", value=0, snapshot="S1", profile="P1", sourceAnchorRefs=["A-1"])
        plan = plan_interrupt_interactions("T", "P1", "S1", [SOURCE], vector_expectations=[entry], anchor_ids=["A-1"])
        row = next(r for r in plan["rows"] if r["candidateId"] == vid)
        self.assertEqual(row["expectations"]["pending"]["state"], "defined")
        self.assertIn("event_mask:A", row["familyRefs"])
        self.assertFalse(row["verified"])
        stale = plan_interrupt_interactions("T", "P1", "S1", [SOURCE],
                                          vector_expectations=[dict(entry, snapshot="old")], anchor_ids=["A-1"])
        self.assertEqual(next(r for r in stale["rows"] if r["candidateId"] == vid)["expectations"]["pending"]["state"], "unknown")
        with self.assertRaises(ValueError):
            plan_interrupt_interactions("T", "P1", "S1", [SOURCE], vector_expectations=[dict(entry, vectorId="missing")])

    def test_families_vectors_and_separate_expectations_register(self):
        plan = plan_interrupt_interactions("T1", "P1", "S1", [SOURCE, OTHER], page_size=4)
        rows = plan["rows"]
        self.assertEqual(len(rows), len({r["id"] for r in rows}))
        self.assertEqual(len([r for r in rows if "stimulus" in r]), 128)
        families = {r["selections"].get("interruptFamily") for r in rows}
        self.assertTrue({"event_mask", "event_clear", "unmask_pending", "multi_source",
                         "level_continuation", "reset_event"} <= families)
        vectors = [r for r in rows if "stimulus" in r and r["selections"]["interruptSource"] == "A"]
        self.assertTrue(any(r["stimulus"] == dict(event=True, maskBefore=True, masked=False, clear=True,
                                                reset=True, pendingBefore=True) for r in vectors))
        self.assertTrue(all(set(r["expectations"]) == {"pending", "irq", "cause", "other_source_pending"}
                            and all(e["state"] == "unknown" for e in r["expectations"].values())
                            and not r["verified"] for r in vectors))
        self.assertEqual(len(plan["queue"]), 4)
        self.assertFalse(plan["cursor"]["exhausted"])
        self.assertEqual({i["id"] for i in plan["interactions"]}, {r["id"] for r in rows})
        self.assertTrue(all(not i["behaviorVerified"] for i in plan["interactions"]))

    def test_obligations_are_explicit_and_never_pass(self):
        vid = event_interaction_vectors(SOURCE, profile="P1", snapshot="S1")[0]["id"]
        plan = plan_interrupt_interactions("T1", "P1", "S1", [SOURCE],
                                          obligation_map={vid: ["OB-1"], "event_mask:A": ["OB-MISSING"]},
                                          known_obligations=["OB-1"])
        rows = {r["candidateId"]: r for r in plan["rows"]}
        self.assertEqual(rows[vid]["obligationRefs"], ["OB-1"])
        self.assertEqual(rows["event_mask:A"]["obligationState"], "unknown_obligation")
        self.assertFalse(rows[vid]["verified"])
        with self.assertRaises(ValueError):
            plan_interrupt_interactions("T1", "P1", "S1", [SOURCE], obligation_map={"ghost": ["OB-1"]})

    def test_cursor_preserves_remainder_and_rejects_changed_scope(self):
        first = plan_interrupt_interactions("T1", "P1", "S1", [SOURCE], page_size=10)
        second = plan_interrupt_interactions("T1", "P1", "S1", [SOURCE], page_size=10, cursor=first["cursor"])
        self.assertEqual(second["queue"][0]["ordinal"], "10")
        with self.assertRaises(ValueError):
            plan_interrupt_interactions("T1", "P1", "S1", [dict(SOURCE, maskStage="pending_gate")],
                                        cursor=first["cursor"])
        foreign = dict(OTHER, snapshotId="S0")
        plan = plan_interrupt_interactions("T1", "P1", "S1", [SOURCE, foreign])
        self.assertEqual(plan["rejected"], [dict(sourceId="B", reason="source_mismatch")])
        self.assertFalse(any("B" in r["selections"].get("interruptSources", "") for r in plan["rows"]))

    def test_unknown_basis_and_edge_level_applicability(self):
        plan = plan_interrupt_interactions("T1", "P1", "S1", [SOURCE, OTHER],
                                          expectations=[dict(candidateId="event_mask:A", slot="irq",
                                                             value=0, sourceAnchorRefs=[])])
        rows = {r["candidateId"]: r for r in plan["rows"]}
        self.assertEqual(rows["event_mask:A"]["expectations"]["irq"]["reason"], "missing_basis")
        self.assertNotIn("level_continuation:B", rows)
        self.assertIn("level_continuation:A", rows)
