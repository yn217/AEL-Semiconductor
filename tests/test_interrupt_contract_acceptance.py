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

    def test_injected_faults_are_caught_by_the_same_oracle_comparison(self):
        mismatches = 0
        for pending, event, prev, mask, clear in itertools.product((0, 1), repeat=5):
            rise = int(event == 1 and prev == 0)
            want = ref_pending_edge_notify_gate(pending, rise, clear, "hw_set")
            if faulty_step(SPEC, pending, event, prev, mask, clear)["pending"] != want:
                mismatches += 1
        self.assertGreater(mismatches, 0)
        wrong_priority = ic.step(dict(SPEC, clearSetPriority="sw_clear"), 1, 1, 0, 0, clear=1)["pending"]
        self.assertNotEqual(wrong_priority, ref_pending_edge_notify_gate(1, 1, 1, "hw_set"))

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
        self.assertEqual(hit, [dict(code="CLEAR_SET_PRIORITY_UNKNOWN", status=U, sourceAnchorRefs=[])])
        self.assertEqual(ic.step(spec, 1, 1, 0, 0, clear=1)["pending"], U)
        self.assertEqual(ic.check_source(SPEC), [])

    def test_exploration_plan_has_no_expectation_for_clear_race_until_stated(self):
        row = {r["id"]: r for r in ie.build_plan([dict(id="A", triggerKind="edge", maskStage="notify_gate", clearRule="declared")])}["event_clear:A"]
        self.assertEqual(row["expectations"]["pending"]["state"], "unknown")
        self.assertEqual(row["explorationState"], "unexplored")

    def test_diagnostic_shows_evidence_location(self):
        findings = ic.check_source(dict(SPEC, clearSetPriority=None, sourceAnchorRefs=["SPEC-A1", "SPEC-A2"]))
        self.assertEqual([f["code"] for f in findings], ["CLEAR_SET_PRIORITY_UNKNOWN"])
        self.assertEqual(findings[0]["sourceAnchorRefs"], ["SPEC-A1", "SPEC-A2"])
        payload = ic.source_payload("INT-1", dict(SPEC, clearSetPriority=None, sourceAnchorRefs=["SPEC-A1"]), "S1", "P1")
        rule = {r["rule"]: r for r in payload["rules"]}["clearSetPriority"]
        self.assertEqual((rule["state"], rule["value"], rule["sourceAnchorRefs"]), (U, None, ["SPEC-A1"]))

    def test_no_evidence_is_shown_as_empty_not_invented(self):
        findings = ic.check_source(dict(SPEC, clearSetPriority=None))
        self.assertEqual(findings[0]["sourceAnchorRefs"], [])

    def test_conflicting_priority_between_csr_and_source_is_detected(self):
        spec = dict(SPEC, csrFieldRef="F", sourceAnchorRefs=["SPEC-A1"])
        reg = dict(width=8, fields=[dict(name="F", lsb=0, msb=0, access="W1C", reset=0, priority="sw_clear")])
        hit = [f for f in ic.check_source(spec, csr_register=reg) if f["code"] == "CSR_PRIORITY_MISMATCH"]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0]["sourceAnchorRefs"], ["SPEC-A1"])
        agree = dict(reg, fields=[dict(reg["fields"][0], priority="hw_set")])
        self.assertNotIn("CSR_PRIORITY_MISMATCH", codes(ic.check_source(spec, csr_register=agree)))


class At03UndefinedNotMixed(unittest.TestCase):
    def test_unknown_is_not_zero(self):
        o = ic.step(dict(SPEC, maskStage=None), 0, 1, 0, 1)
        self.assertEqual(o["pending"], U)
        self.assertNotEqual(o["pending"], 0)
        self.assertEqual(ic.step(SPEC, 0, 0, 0, 1)["pending"], 0)

    def test_unknown_not_applicable_and_unexplored_stay_distinct(self):
        rows = {r["id"]: r for r in ie.build_plan(
            [dict(id="E", triggerKind="edge", maskStage="notify_gate", clearRule="declared"), dict(id="X")], excluded={"event_mask:E": dict(reason="out of scope", sourceAnchorRefs=["SCOPE-1"], approvedBy="reviewer")})}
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
    def test_viewer_navigates_between_interrupt_text_and_rtl_pattern(self):
        text = (ROOT / "viewer" / "components" / "hierarchy.js").read_text(encoding="utf-8")
        line = next(l for l in text.splitlines() if "renderInterruptContract(result" in l)
        self.assertRegex(line, r"(jump|reveal|navigate|open[A-Z]\w*|scrollTo)\w*\(",
                         "NOT IMPLEMENTED: selecting an interrupt rule only stores dataset.selected; "
                         "no jump to the spec original / RTL / pattern, nor back (docs/45 §5, 45-AT-04)")


class At05StaleEvidence(unittest.TestCase):
    @staticmethod
    def record(snapshot, profile):
        return dict(schemaVersion=1, id="INT-1", kind="InterruptSource", snapshotId=snapshot, profileId=profile,
                    instancePath=["top"], sourceAnchorRefs=["A"], lifecycle="draft", triggerKind="edge",
                    polarity="active_high", domainRef={"state": "unknown"}, pendingRule="set_on_event",
                    maskStage="after_pending", clearRule="w1c", priorityRef={"state": "unknown"}, routeRefs=[])

    def test_viewer_passes_current_profile_not_the_response_profile(self):
        text = (ROOT / "viewer" / "components" / "hierarchy.js").read_text(encoding="utf-8")
        line = next(l for l in text.splitlines() if "renderInterruptContract(result" in l)
        self.assertIn("profile:profileId", line)
        self.assertNotIn("body.data.profile", line)

    def test_current_snapshot_and_profile_pass(self):
        self.assertEqual(im.check_set([self.record("S1", "P1")], snapshot_id="S1", profile_id="P1", anchor_ids={"A"}), [])

    def test_old_snapshot_or_profile_is_not_current(self):
        self.assertIn("SNAPSHOT_MISMATCH", codes(im.check_set([self.record("S0", "P1")], snapshot_id="S1", profile_id="P1", anchor_ids={"A"})))
        self.assertIn("PROFILE_MISMATCH", codes(im.check_set([self.record("S1", "P0")], snapshot_id="S1", profile_id="P1", anchor_ids={"A"})))

    def test_old_exploration_evidence_is_not_counted_explored_after_snapshot_change(self):
        sources = [dict(id="A", triggerKind="edge", maskStage="notify_gate", clearRule="declared", profileId="P1", snapshotId="S1")]
        old = ie.build_plan(sources, explored=["event_mask:A"], snapshot="S0")
        new = ie.build_plan(sources, explored=["event_mask:A"], snapshot="S1")
        state = {r["id"]: r["explorationState"] for r in new}["event_mask:A"]
        self.assertEqual({r["id"]: r["snapshot"] for r in old}["event_mask:A"], "S0")
        self.assertEqual(state, "stale_evidence")

    def test_evidence_bound_to_current_snapshot_and_profile_counts_and_old_does_not(self):
        sources = [dict(id="A", triggerKind="edge", maskStage="notify_gate", clearRule="declared", profileId="P1", snapshotId="S1")]

        def state(proof, snapshot="S1", profile="P1"):
            rows = ie.build_plan(sources, explored={"event_mask:A": proof}, snapshot=snapshot, profile=profile)
            return {r["id"]: r["explorationState"] for r in rows}["event_mask:A"]

        self.assertEqual(state(dict(snapshot="S1", profile="P1")), "explored")
        self.assertEqual(state(dict(snapshot="S0", profile="P1")), "stale_evidence")
        self.assertEqual(state(dict(snapshot="S1", profile="P0")), "stale_evidence")
        self.assertEqual(state(dict(snapshot="S1", profile="P1"), snapshot="S2"), "stale_evidence")
        self.assertEqual(state(None), "stale_evidence")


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
