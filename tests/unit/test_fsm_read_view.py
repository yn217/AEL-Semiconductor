import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import fsm_view_model as fv

S, P = "a" * 64, "rtl"


def rec(rid, kind, **extra):
    return dict(id=rid, kind=kind, snapshotId=S, profileId=P, sourceAnchors=["ANC-1"], **extra)


def state(rid, value=None):
    enc = {"status": "unknown"} if value is None else {"status": "defined", "width": 2, "value": str(value)}
    return rec(rid, "State", label=rid.lower(), encoding=enc)


def move(rid, src, dst, priority=None, guard=None):
    return rec(rid, "Transition", fromRef=src, toRef=dst, guardRef=guard or {"status": "unknown"},
               priority={"status": "unknown"} if priority is None else {"status": "defined", "value": priority},
               priorityAnchors=[] if priority is None else ["ANC-2"])


def fsm(reset="S-IDLE", **over):
    return rec("FSM-A", "Fsm", stateRefs=["S-IDLE", "S-RUN"], transitionRefs=["T-A", "T-B"],
               resetRule={"status": "defined", "stateRef": reset} if reset else {"status": "unknown"}, **over)


def good():
    return [fsm(), state("S-IDLE", 0), state("S-RUN"), move("T-A", "S-IDLE", "S-RUN", guard="G-1"),
            move("T-B", "S-IDLE", "S-RUN")]


class ReadViewTests(unittest.TestCase):
    def test_missing_snapshot_and_ambiguous_references_do_not_render_as_valid(self):
        records = good()
        del records[1]['snapshotId']
        result = fv.read_view(S, P, records)
        self.assertEqual((result['excluded'], result['fsms'][0]['status']), (1, 'invalid'))
        records = good()
        records.append(dict(records[1]))
        self.assertEqual(fv.read_view(S, P, records)['fsms'][0]['status'], 'invalid')

    def test_normal_view_keeps_ids_and_unknowns(self):
        v = fv.read_view(S, P, good())
        self.assertEqual((v["status"], v["excluded"]), ("ok", 0))
        entry = v["fsms"][0]
        self.assertEqual([t["id"] for t in entry["fsm"]["transitions"]], ["T-A", "T-B"])
        self.assertIsNone(entry["fsm"]["transitions"][0]["priority"])
        self.assertIsNone(entry["fsm"]["states"][1]["encoding"])
        self.assertEqual(entry["coreDiagnostics"]["priority-missing"], dict(state="issue", refs=["T-A", "T-B"]))
        self.assertNotIn("reachability", entry["coreDiagnostics"])

    def test_anchored_distinct_priorities_are_unknown_without_stated_direction(self):
        records = good()
        records[3], records[4] = move("T-A", "S-IDLE", "S-RUN", 0), move("T-B", "S-IDLE", "S-RUN", 1)
        entry = fv.read_view(S, P, records)["fsms"][0]
        self.assertEqual(entry["coreDiagnostics"]["priority-missing"], dict(state="unknown", refs=[]))

    def test_priority_without_anchor_is_not_shown_as_ok(self):
        records = good()
        records[3], records[4] = move("T-A", "S-IDLE", "S-RUN", 0), move("T-B", "S-IDLE", "S-RUN", 1)
        records[3]["priorityAnchors"] = []
        entry = fv.read_view(S, P, records)["fsms"][0]
        self.assertIsNone(entry["fsm"]["transitions"][0]["priority"])
        self.assertEqual(entry["coreDiagnostics"]["priority-missing"], dict(state="issue", refs=["T-A"]))

    def test_transition_event_is_passed_to_the_editor_and_unstated_event_is_none(self):
        records = good()
        records[3]["event"], records[4]["event"] = "start", None
        moves = fv.read_view(S, P, records)["fsms"][0]["fsm"]["transitions"]
        self.assertEqual([m["event"] for m in moves], ["start", None])

    def test_guard_reference_resolves_only_within_the_requested_profile(self):
        records = good() + [rec("G-1", "Guard", label="start && !reset")]
        move_view = fv.read_view(S, P, records)["fsms"][0]["fsm"]["transitions"][0]
        self.assertEqual((move_view["guard"], move_view["guardRef"]), ("start && !reset", "G-1"))
        records[-1]["profileId"] = "gate"
        entry = fv.read_view(S, P, records)["fsms"][0]
        self.assertIsNone(entry["fsm"]["transitions"][0]["guard"])
        self.assertIn("T-A", entry["coreDiagnostics"]["guard-unknown"]["refs"])
        records[-1]["profileId"], records[-1]["kind"] = P, "Action"
        self.assertIsNone(fv.read_view(S, P, records)["fsms"][0]["fsm"]["transitions"][0]["guard"])

    def test_equal_priority_values_are_unresolved(self):
        records = good()
        records[3], records[4] = move("T-A", "S-IDLE", "S-RUN", 0), move("T-B", "S-IDLE", "S-RUN", 0)
        entry = fv.read_view(S, P, records)["fsms"][0]
        self.assertEqual(entry["coreDiagnostics"]["priority-missing"], dict(state="issue", refs=["T-A", "T-B"]))

    def test_reset_unknown_leaves_initial_unresolved(self):
        records = good()
        records[0] = fsm(reset=None)
        entry = fv.read_view(S, P, records)["fsms"][0]
        self.assertTrue(all(s["initial"] is None for s in entry["fsm"]["states"]))
        self.assertEqual(entry["coreDiagnostics"]["initial-undefined"]["state"], "issue")

    def test_layout_independent_digest(self):
        a = fv.read_view(S, P, good())["fsms"][0]["semanticDigest"]
        self.assertEqual(a, fv.read_view(S, P, list(reversed(good())))["fsms"][0]["semanticDigest"])

    def test_other_profile_or_snapshot_excluded(self):
        records = good() + [dict(fsm(), id="FSM-B", profileId="gate"), dict(fsm(), id="FSM-C", snapshotId="b" * 64)]
        v = fv.read_view(S, P, records)
        self.assertEqual((v["excluded"], [f["id"] for f in v["fsms"]]), (2, ["FSM-A"]))

    def test_only_other_profile_or_empty_is_unknown(self):
        self.assertEqual(fv.read_view(S, P, [dict(r, profileId="gate") for r in good()])["status"], "unknown")
        self.assertEqual(fv.read_view(S, P, [])["status"], "unknown")

    def test_malformed_record_is_reported_not_raised(self):
        records = good()
        records[3]["priority"] = {"status": "defined", "value": True}
        records[0]["stateRefs"] = ["S-IDLE", "S-IDLE"]
        v = fv.read_view(S, P, records)
        self.assertEqual(v["fsms"][0]["status"], "invalid")
        self.assertEqual(fv.read_view(S, P, [dict(fsm(), stateRefs="x")])["fsms"][0]["status"], "invalid")


class Wiring(unittest.TestCase):
    def test_openapi_documents_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        self.assertIn("/api/fsm/{snapshot}", spec["paths"])
        self.assertIn("/api/fsm/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_imports_viewer_module_which_reuses_editor_model(self):
        self.assertIn("features/contracts/fsm-contract.mjs", (ROOT / "viewer/app/app.js").read_text(encoding="utf-8"))
        module = (ROOT / "viewer/features/contracts/fsm-contract.mjs").read_text(encoding="utf-8")
        self.assertIn("operation-combination/fsm-editor.mjs", module)
        self.assertIn("/api/fsm/", module)

    def test_node_viewer_test(self):
        r = subprocess.run(["node", str(ROOT / "tests/fsm_contract.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
