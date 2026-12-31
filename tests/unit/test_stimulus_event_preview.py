"""Fixed DUT event matching controls for EXT-130."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.stimulus_event_preview import match_events


def fixture():
    manifest = dict(runId="R", scopeDigest="S", bindingDigest="B", current=True, windowClosed=True)
    cell = dict(domain="clk", instance="top.fifo", edge=1, phase="sampled", signal="wr", value=1)
    plan = [dict(cell, id="P", kind="present"), dict(cell, id="A", kind="accept", dependsOn=["P"])]
    common = {k: manifest[k] for k in ("runId", "scopeDigest", "bindingDigest")}
    events = [dict(cell, **common, eventRef="E1", eventKind="presented", sourceKind="dut_input",
                   quality="known", sourceRef="trace#1", transactionRef="TX"),
              dict(cell, **common, eventRef="E2", eventKind="accepted", sourceKind="dut_operation",
                   quality="known", sourceRef="trace#2", transactionRef="TX")]
    plan[1]["edge"] = events[1]["edge"] = 2
    return plan, events, manifest


class StimulusEventPreviewTest(unittest.TestCase):
    def test_terminal_events_are_mutually_exclusive_for_each_plan_kind(self):
        for kind in ("accept", "reject", "timeout"):
            plan, events, manifest = fixture()
            plan[1]["kind"] = kind
            events.append(dict(events[1], eventRef="E3", eventKind="rejected"))
            self.assertEqual(match_events(plan, events, manifest)["status"], "conflict")
        plan, events, manifest = fixture()
        plan[1]["kind"] = "timeout"
        events.append(dict(events[1], eventRef="E3", eventKind="timeout", sourceKind="operation_monitor"))
        self.assertEqual(match_events(plan, events, manifest)["status"], "conflict")

    def test_present_accept_and_order(self):
        plan, events, manifest = fixture()
        before = deepcopy((plan, events, manifest))
        result = match_events(plan, events, manifest)
        self.assertEqual((result["status"], result["checkpointStatus"]), ("matched", "not_evaluated"))
        self.assertEqual((plan, events, manifest), before)
        plan[1]["edge"] = events[1]["edge"] = 0
        self.assertEqual(match_events(plan, events, manifest)["status"], "mismatch")

    def test_rejection_timeout_and_presentation_are_distinct(self):
        plan, events, manifest = fixture()
        events[1]["eventKind"] = "rejected"
        self.assertEqual(match_events(plan, events, manifest)["status"], "mismatch")
        events[1].update(eventKind="timeout", sourceKind="operation_monitor")
        self.assertEqual(match_events(plan, events, manifest)["status"], "timeout")
        self.assertEqual(match_events(plan, events[:1], manifest)["status"], "unknown")
        manifest["windowClosed"] = False
        self.assertEqual(match_events(plan, events[:1], manifest)["status"], "pending")

    def test_driver_logs_scope_and_conflicts(self):
        plan, events, manifest = fixture()
        events[1]["sourceKind"] = "driver"
        self.assertEqual(match_events(plan, events, manifest)["status"], "unknown")
        plan, events, manifest = fixture()
        events[1]["runId"] = "other"
        self.assertEqual(match_events(plan, events, manifest)["status"], "conflict")
        plan, events, manifest = fixture()
        events.append(dict(events[1], eventRef="E3"))
        self.assertEqual(match_events(plan, events, manifest)["status"], "ambiguous")
        events[-1] = dict(events[1], value=0)
        self.assertEqual(match_events(plan, events, manifest)["status"], "conflict")
        plan, events, manifest = fixture()
        events[1]["transactionRef"] = "OTHER"
        self.assertEqual(match_events(plan, events, manifest)["status"], "mismatch")

    def test_no_event_reuse_or_cross_domain_order(self):
        plan, events, manifest = fixture()
        plan.append(dict(plan[0], id="P2"))
        self.assertEqual(match_events(plan, events, manifest)["status"], "ambiguous")
        plan, events, manifest = fixture()
        plan[1]["domain"] = events[1]["domain"] = "other"
        self.assertEqual(match_events(plan, events, manifest)["status"], "unknown")
        manifest["current"] = False
        self.assertEqual(match_events(plan, events, manifest)["status"], "stale")


if __name__ == "__main__":
    unittest.main()
