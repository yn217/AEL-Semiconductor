"""Independent docs/41 §7 and §9.5 acceptance cases, using an isolated FSM."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import fsm_contract as core


def fixture():
    return dict(stateWidth=2, resetRule=dict(initial="IDLE"), signals=dict(start=[0, 1], reset=[0, 1]),
                states=[dict(id="IDLE", encoding=0), dict(id="RUN", encoding=1)],
                transitions=[
                    {"id": "start", "event": "start", "from": "IDLE", "to": "RUN", "guard": dict(start=1), "sourceAnchors": ["A-start"]},
                    {"id": "reset", "event": "reset", "from": "IDLE", "to": "IDLE", "guard": dict(reset=1), "sourceAnchors": ["A-reset"]},
                    {"id": "run", "event": "run", "from": "RUN", "to": "RUN", "guard": {}, "actions": ["busy"], "sourceAnchors": ["A-run"]}])


def by_code(items, code):
    return [item for item in items if item["code"] == code]


class FsmAcceptance(unittest.TestCase):
    def test_at01_at02_d01_boundary_and_priority(self):
        fsm = fixture()
        conflict = by_code(core.check_guards(fsm), "guard_overlap_unresolved")
        self.assertEqual(len(conflict), 1)
        self.assertEqual(conflict[0]["scope"]["example"], dict(start=1, reset=1))
        self.assertEqual(conflict[0]["sourceAnchorRefs"], ["A-reset", "A-start"])
        fsm["priorityRule"] = dict(order=["reset", "start"], sourceAnchorRefs=["A-priority"])
        resolved = by_code(core.check_guards(fsm), "guard_overlap_resolved")
        self.assertEqual(resolved[0]["scope"]["selectedTransition"], "reset")
        del fsm["priorityRule"]["sourceAnchorRefs"]
        self.assertEqual(len(by_code(core.check_guards(fsm), "guard_overlap_unresolved")), 1)

    def test_at03_d02_hold_requires_evidence(self):
        fsm = fixture()
        self.assertEqual([d["scope"]["count"] for d in by_code(core.check_guards(fsm), "guard_hole")], [1])
        fsm.update(holdPolicy="implicit_hold", holdPolicyAnchors=["A-hold"])
        self.assertEqual(len(by_code(core.check_guards(fsm), "guard_hole_held_by_rule")), 1)
        self.assertEqual(by_code(core.check_guards(fsm), "guard_hole"), [])
        self.assertEqual(core.check_guards(dict(fsm, signals=None))[0]["code"], "guard_domain_unknown")

    def test_d03_unique_and_duplicate_encodings(self):
        fsm = fixture()
        self.assertEqual(core.check_encoding(fsm), [])
        fsm["states"][1]["encoding"] = 0
        self.assertEqual([d["code"] for d in core.check_encoding(fsm)], ["encoding_duplicate"])

    def test_at03_d04_unreachable_and_unknown(self):
        fsm = fixture()
        fsm["states"].append(dict(id="DEAD", encoding=2))
        self.assertEqual([d["scope"]["state"] for d in core.check_reachability(fsm)], ["DEAD"])
        fsm["resetRule"] = {}
        self.assertEqual([d["code"] for d in core.check_reachability(fsm)], ["reachability_unknown"])

    def test_d05_self_transition_effect_is_independent(self):
        fsm = fixture()
        effects = [e for e in core.expectations(fsm) if e["transition"] == "run"]
        self.assertEqual([(e["kind"], e["expected"]) for e in effects],
                         [("state_hold", "RUN"), ("effect", ["busy"])])
        del fsm["transitions"][2]["actions"]
        effects = [e for e in core.expectations(fsm) if e["transition"] == "run"]
        self.assertEqual([(e["kind"], e["expected"]) for e in effects],
                         [("state_hold", "RUN"), ("effect_unknown", None)])

    def test_at05_scope_is_not_current_after_change(self):
        result = core.analyze_fsm(fixture(), "S1", "P1")
        self.assertEqual(core.analysis_status(result, "S1", "P1"), "current")
        self.assertEqual(core.analysis_status(result, "S2", "P1"), "stale")
        self.assertEqual(core.analysis_status(result, "S1", "P2"), "stale")
        self.assertEqual(core.analysis_status(core.analyze_fsm(fixture()), "S1", "P1"), "unknown")

    def test_at04_sync_targets_and_reverse_links(self):
        model = core.build_sync_model(fixture(), [
            dict(id="diagram-1", view="diagram", transitionId="start", anchors=["A-start"]),
            dict(id="case-1", view="rtl_case", transitionId="start", anchors=["RTL-1"]),
            dict(id="sva-1", view="sva", transitionId="start", anchors=["SVA-1"])
        ], "S1", "P1")
        for link in ("diagram-1", "case-1", "sva-1"):
            result = core.select(model, link_id=link)
            self.assertEqual(result["transitionId"], "start")
            self.assertEqual(result["cell"], ["IDLE", "start"])
            self.assertEqual(result["targets"]["sva"][0]["anchors"], ["SVA-1"])
        self.assertEqual(core.select(model, transition_id="reset")["targets"]["sva"]["status"], "unknown")

    def test_323_viewer_layout_and_reveal(self):
        result = subprocess.run(["node", str(ROOT / "tests/fsm_navigation_323.test.mjs")],
                                capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
