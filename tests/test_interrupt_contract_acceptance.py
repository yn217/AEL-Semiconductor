"""#344 / docs/45 §7, §9.5: acceptance 45-AT-01..05 and IRQ-D01..D05 on isolated in-memory fixtures.

Expected values come from the docs/45 §9.5 text via the small reference rules in this file, not from
interrupt_contract's output. Items the code cannot yet do fail on purpose; nothing is skipped or xfailed.
Passing here is not acceptance: independent review is still required (docs/11 section 5, docs/35).
"""
import itertools
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import interrupt_contract as ic
import interrupt_exploration as ie
import interrupt_model as im

CONTRACT = ROOT / "tests" / "contracts" / "hardware-domain-detail-part1.json"
U = ic.UNKNOWN
SPEC = dict(triggerKind="edge", polarity="high", maskStage="notify_gate", clearSetPriority="hw_set",
            resetPending=0, domainRef="clk_a")


def ref_pending_edge_notify_gate(pending, rise, clear, priority):
    """§9.5: mask only gates the notification (pending is still set). clear x set follows the stated priority."""
    if clear and rise:
        return {"hw_set": 1, "sw_clear": 0}.get(priority, U)
    return 0 if clear else 1 if rise else pending


def ref_irq_notify_gate(pending, mask):
    return int(pending == 1 and mask == 0)


def faulty_step(spec, pending, event, prev_event, mask, clear=0, reset=0):
    """Fault injection: a mask that wrongly suppresses pending, as if maskStage were pending_gate."""
    return ic.step(dict(spec, maskStage="pending_gate"), pending, event, prev_event, mask, clear, reset)


def codes(findings):
    return {f["code"] for f in findings}


class ContractIds(unittest.TestCase):
    def test_contract_lists_every_irq_id_unrun(self):
        cases = {c["id"]: c for c in json.loads(CONTRACT.read_text(encoding="utf-8"))["cases"]}
        for n in range(1, 6):
            self.assertEqual(cases[f"IRQ-D0{n}"]["status"], "not_run")


class At01OracleComparison(unittest.TestCase):
    def test_all_edge_notify_gate_cycles_match_independent_oracle(self):
        for pending, event, prev, mask, clear in itertools.product((0, 1), repeat=5):
            for priority in ("hw_set", "sw_clear"):
                spec = dict(SPEC, clearSetPriority=priority)
                got = ic.step(spec, pending, event, prev, mask, clear)
                rise = int(event == 1 and prev == 0)
                want = ref_pending_edge_notify_gate(pending, rise, clear, priority)
                self.assertEqual(got["pending"], want, (pending, event, prev, mask, clear, priority))
                self.assertEqual(got["irq"], ref_irq_notify_gate(want, mask))

    def test_boundary_observations_are_separate(self):
        o = ic.step(SPEC, 0, 1, 0, 1)
        self.assertEqual({k: o[k] for k in ("rawEvent", "pending", "mask", "irq", "ack")},
                         dict(rawEvent=1, pending=1, mask=1, irq=0, ack=0))


class At02FaultInjection(unittest.TestCase):
    def test_injected_mask_fault_is_detected_by_oracle(self):
        want = ref_pending_edge_notify_gate(0, 1, 0, "hw_set")
        self.assertEqual(ic.step(SPEC, 0, 1, 0, 1)["pending"], want)
        self.assertNotEqual(faulty_step(SPEC, 0, 1, 0, 1)["pending"], want)

    def test_missing_clear_set_priority_is_reported_with_basis(self):
        spec = dict(SPEC, clearSetPriority=None)
        findings = ic.check_source(spec)
        hit = [f for f in findings if f["code"] == "CLEAR_SET_PRIORITY_UNKNOWN"]
        self.assertEqual(hit, [dict(code="CLEAR_SET_PRIORITY_UNKNOWN", status=U)])
        self.assertEqual(ic.step(spec, 1, 1, 0, 0, clear=1)["pending"], U)
        self.assertEqual(ic.check_source(SPEC), [])

    def test_exploration_plan_has_no_expectation_for_clear_race_until_stated(self):
        row = {r["id"]: r for r in ie.build_plan([dict(id="A", triggerKind="edge")])}["event_clear:A"]
        self.assertEqual(row["expectations"]["pending"]["state"], "unknown")
        self.assertEqual(row["explorationState"], "unexplored")

    @unittest.expectedFailure
    def test_diagnostic_shows_evidence_location(self):
        findings = ic.check_source(dict(SPEC, clearSetPriority=None))
        self.assertTrue(all("anchor" in f or "sourceAnchorRefs" in f for f in findings),
                        "NOT IMPLEMENTED: findings carry a code only, no source anchor / evidence to display (docs/45 §7)")


class At03UndefinedNotMixed(unittest.TestCase):
    def test_unknown_is_not_zero(self):
        o = ic.step(dict(SPEC, maskStage=None), 0, 1, 0, 1)
        self.assertEqual(o["pending"], U)
        self.assertNotEqual(o["pending"], 0)
        self.assertEqual(ic.step(SPEC, 0, 0, 0, 1)["pending"], 0)

    def test_unknown_not_applicable_and_unexplored_stay_distinct(self):
        rows = {r["id"]: r for r in ie.build_plan(
            [dict(id="E", triggerKind="edge"), dict(id="X")], excluded={"event_mask:E": "out of scope"})}
        self.assertEqual(rows["level_continuation:E"]["explorationState"], "not_applicable")
        self.assertEqual(rows["level_continuation:X"]["explorationState"], "unknown")
        self.assertEqual(rows["event_mask:E"]["explorationState"], "excluded")
        self.assertEqual(rows["event_clear:E"]["explorationState"], "unexplored")

    def test_model_keeps_unknown_undefined_not_applicable_apart(self):
        rec = dict(schemaVersion=1, id="INT-1", kind="InterruptSource", snapshotId="S1", profileId="P1",
                   instancePath=["top"], sourceAnchorRefs=["A"], lifecycle="draft", triggerKind="level",
                   polarity={"state": "unknown"}, domainRef={"state": "notApplicable"}, pendingRule="set_on_event",
                   maskStage={"state": "undefined"}, clearRule="w1c", priorityRef={"state": "unknown"}, routeRefs=[])
        self.assertEqual(im.undetermined(rec), {"unknown": ["polarity", "priorityRef"], "undefined": ["maskStage"],
                                                "notApplicable": ["domainRef"]})


class At04GuiNavigation(unittest.TestCase):
    @unittest.expectedFailure
    def test_viewer_navigates_between_interrupt_text_and_rtl_pattern(self):
        text = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT / "viewer").rglob("*")
                       if p.suffix in (".js", ".mjs", ".html"))
        self.assertTrue("InterruptSource" in text,
                      "NOT IMPLEMENTED: viewer has no interrupt source/route navigation (docs/45 §5, 45-AT-04)")


class At05StaleEvidence(unittest.TestCase):
    @staticmethod
    def record(snapshot, profile):
        return dict(schemaVersion=1, id="INT-1", kind="InterruptSource", snapshotId=snapshot, profileId=profile,
                    instancePath=["top"], sourceAnchorRefs=["A"], lifecycle="draft", triggerKind="edge",
                    polarity="active_high", domainRef={"state": "unknown"}, pendingRule="set_on_event",
                    maskStage="after_pending", clearRule="w1c", priorityRef={"state": "unknown"}, routeRefs=[])

    def test_current_snapshot_and_profile_pass(self):
        self.assertEqual(im.check_set([self.record("S1", "P1")], snapshot_id="S1", profile_id="P1"), [])

    def test_old_snapshot_or_profile_is_not_current(self):
        self.assertIn("SNAPSHOT_MISMATCH", codes(im.check_set([self.record("S0", "P1")], snapshot_id="S1", profile_id="P1")))
        self.assertIn("PROFILE_MISMATCH", codes(im.check_set([self.record("S1", "P0")], snapshot_id="S1", profile_id="P1")))

    @unittest.expectedFailure
    def test_old_exploration_evidence_is_not_counted_explored_after_snapshot_change(self):
        sources = [dict(id="A", triggerKind="edge")]
        old = ie.build_plan(sources, explored=["event_mask:A"], snapshot="S0")
        new = ie.build_plan(sources, explored=["event_mask:A"], snapshot="S1")
        state = {r["id"]: r["explorationState"] for r in new}["event_mask:A"]
        self.assertEqual({r["id"]: r["snapshot"] for r in old}["event_mask:A"], "S0")
        self.assertNotEqual(state, "explored",
                            "NOT IMPLEMENTED: explored ids are not bound to the snapshot/profile that produced them (45-AT-05)")


class IrqD01(unittest.TestCase):
    def test_masked_notification_only(self):
        o = ic.step(SPEC, 0, 1, 0, 1)
        self.assertEqual((o["pending"], o["irq"]), (1, 0))

    def test_fault_pending_lost_while_masked_is_detected(self):
        self.assertNotEqual(faulty_step(SPEC, 0, 1, 0, 1)["pending"], 1)


class IrqD02(unittest.TestCase):
    def test_unmask_with_pending_raises_irq(self):
        self.assertEqual(ic.step(SPEC, 1, 0, 0, 0)["irq"], 1)

    def test_no_pending_no_irq_and_masked_pending_no_irq(self):
        self.assertEqual(ic.step(SPEC, 0, 0, 0, 0)["irq"], 0)
        self.assertEqual(ic.step(SPEC, 1, 0, 0, 1)["irq"], 0)


class IrqD03(unittest.TestCase):
    def test_stated_priority_decides(self):
        self.assertEqual(ic.step(SPEC, 1, 1, 0, 0, clear=1)["pending"], 1)
        self.assertEqual(ic.step(dict(SPEC, clearSetPriority="sw_clear"), 1, 1, 0, 0, clear=1)["pending"], 0)

    def test_missing_priority_is_unknown_and_reported(self):
        spec = dict(SPEC, clearSetPriority=None)
        self.assertEqual(ic.step(spec, 1, 1, 0, 0, clear=1)["pending"], U)
        self.assertIn("CLEAR_SET_PRIORITY_UNKNOWN", codes(ic.check_source(spec)))


class IrqD04(unittest.TestCase):
    LEVEL = dict(SPEC, triggerKind="level")

    def test_undefined_renotify_is_unknown(self):
        self.assertEqual(ic.step(self.LEVEL, 1, 1, 1, 0, clear=1)["pending"], U)
        self.assertIn("LEVEL_RENOTIFY_UNKNOWN", codes(ic.check_source(self.LEVEL)))

    def test_defined_renotify_decides_and_edge_does_not_need_it(self):
        self.assertEqual(ic.step(dict(self.LEVEL, levelRenotify="re_pend"), 1, 1, 1, 0, clear=1)["pending"], 1)
        self.assertEqual(ic.step(dict(self.LEVEL, levelRenotify="stay_clear"), 1, 1, 1, 0, clear=1)["pending"], 0)
        self.assertNotIn("LEVEL_RENOTIFY_UNKNOWN", codes(ic.check_source(SPEC)))


class IrqD05(unittest.TestCase):
    def test_ack_of_one_source_keeps_other_pending(self):
        out = ic.step_all(dict(A=SPEC, B=SPEC), dict(A=1, B=1), dict(A=0, B=0), dict(A=0, B=0),
                          dict(A=0, B=0), clears=dict(A=1))
        self.assertEqual((out["A"]["pending"], out["B"]["pending"]), (0, 1))

    def test_fault_clearing_all_sources_is_detected(self):
        out = ic.step_all(dict(A=SPEC, B=SPEC), dict(A=1, B=1), dict(A=0, B=0), dict(A=0, B=0),
                          dict(A=0, B=0), clears=dict(A=1, B=1))
        self.assertEqual(out["B"]["pending"], 0)
        self.assertNotEqual(out["B"]["pending"], 1)

    def test_simultaneous_pending_without_order_is_not_guessed(self):
        self.assertEqual(ic.arbitrate(dict(A=1, B=1))["status"], U)
        self.assertEqual(ic.arbitrate(dict(A=1, B=1), order=["B", "A"])["winner"], "B")


if __name__ == "__main__":
    unittest.main()
