"""#379: docs/52 acceptance (52-AT-01..05, COH-D01..D05) on isolated in-memory fixtures.

Expected values come from the docs/52 text (sections 7 and 9.2) via the small reference rules in this file,
not from calling coherency_* for the expectation. Passing here is not acceptance: independent review is still required
(docs/11 section 5, docs/35). The fixture is a provisional spec, not a product execution result.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import coherency_contract as coh
import coherency_exploration as exp
import coherency_view as view

CONTRACT = ROOT / "tests" / "contracts" / "hardware-domain-detail-part2.json"
S = dict(snapshotId="s1", profileId="p1")


def model(**over):
    base = dict(protocolRef="PROTO-X", lineBytes=64, orderingModelRef="ORD-1", agentRefs=["a0", "a1"],
                stateRefs=[dict(id="W", permission="write"), dict(id="R", permission="read"), dict(id="U")],
                invariants=[dict(id="INV-W", kind="single_writer", adopted=True)],
                transitions=[{"from": "W", "on": "snoop", "phase": "req", "to": "R"}])
    base.update(over)
    return base


def ref_writers(rows, perms):
    """docs/52 9.1/9.2: writers are agents in a write-permission state; None if any state's permission is undeclared."""
    states = [perms.get(r["stateRef"]) for r in rows]
    n = sum(p == "write" for p in states)
    if n >= 2:
        return "violation"
    return "unknown" if any(p is None for p in states) else "pass"


PERMS = {"W": "write", "R": "read", "U": None}


def rows(*states, line="L0"):
    return [dict(lineRef=line, agentRef=f"a{i}", stateRef=s) for i, s in enumerate(states)]


def inv_status(m, r):
    return {x["lineRef"] if "lineRef" in x else None: x["status"] for x in coh.check_invariants(m, r)}


class ContractIds(unittest.TestCase):
    def test_contract_lists_every_coh_id_unrun(self):
        cases = {c["id"]: c for c in json.loads(CONTRACT.read_text(encoding="utf-8"))["cases"]}
        for n in range(1, 6):
            self.assertEqual(cases[f"COH-D0{n}"]["status"], "not_run")


class AT01OracleCompare(unittest.TestCase):
    def test_normal_and_boundary_match_oracle(self):
        for states in (("W", "R"), ("R", "R"), ("W",), ("R",)):
            r = rows(*states)
            m = model(agentRefs=[row["agentRef"] for row in r])
            self.assertEqual(coh.check_invariants(m, r)[0]["status"], ref_writers(r, PERMS), states)

    def test_fault_boundary_two_writers_differs_from_one(self):
        self.assertEqual(coh.check_invariants(model(), rows("W", "W"))[0]["status"], ref_writers(rows("W", "W"), PERMS))
        self.assertNotEqual(coh.check_invariants(model(), rows("W", "R"))[0]["status"], "violation")

    def test_line_bytes_boundary(self):
        for n, ok in ((1, True), (64, True), (48, True), (0, False), (-8, False)):
            bad = "BAD_LINE_BYTES" in {f["code"] for f in coh.check_model(model(lineBytes=n))}
            self.assertEqual(not bad, ok, n)
        self.assertIn("LINE_BYTES_UNKNOWN", {f["code"] for f in coh.check_model(model(lineBytes="unknown"))})

    def test_eviction_and_snoop_normal_and_boundary_match_oracle(self):
        evict_defined = model(transitions=[{"from": "W", "on": "snoop", "phase": "req", "to": "R"},
                                           {"from": "W", "on": "evict", "phase": "req", "to": "U"}])
        cases = [
            (evict_defined, "evict", "owner", []),
            (evict_defined, "snoop", "owner", []),
            (evict_defined, "evict", None, ["unknown"]),
            (model(), "evict", "owner", ["undefined"]),
            (model(), "snoop", "owner", []),
            (model(), "snoop", None, ["unknown"]),
        ]
        for m, kind, rule, expected in cases:
            op = dict(kind=kind, lineRef="L0", phase="req", permissionEffects=[], dataSourceRule=rule)
            self.assertEqual([f["status"] for f in coh.check_operation(m, op, "W")], expected, (kind, rule))


    def test_barrier_normal_and_boundary_match_oracle(self):
        def ref_complete(b):
            """docs/52 7: a barrier is observable only when kind, non-empty targets and observation order are all stated."""
            return b.get("kind") not in (None, "unknown") and b.get("targets") not in (None, [], "unknown") \
                and b.get("observationOrder") not in (None, "unknown")

        base = dict(id="B", kind="full", targets=["L0"], observationOrder="global")
        for b in (base, dict(base, kind=None), dict(base, targets=[]), dict(base, targets="unknown"),
                  dict(base, observationOrder="unknown"), {k: v for k, v in base.items() if k != "observationOrder"}):
            self.assertEqual(coh.check_barrier(b) == [], ref_complete(b), b)


class AT02FaultInjection(unittest.TestCase):
    def test_injected_double_owner_detected_with_evidence(self):
        m = model(invariants=[dict(id="O", kind="single_owner", adopted=True)])
        clean = [dict(lineRef="L0", agentRef="a0", owner="a0"), dict(lineRef="L0", agentRef="a1", owner="a0")]
        self.assertEqual(coh.check_invariants(m, clean)[0]["status"], "pass")
        faulty = [dict(r) for r in clean]
        faulty[1]["owner"] = "a1"
        res = coh.check_invariants(m, faulty)[0]
        self.assertEqual(res["status"], "violation")
        self.assertEqual((res["invariant"], res["lineRef"], res["agents"]), ("O", "L0", ["a0", "a1"]))

    def test_injected_missing_info_detected_with_code(self):
        self.assertEqual(coh.check_model(model(protocolRef=None))[0]["code"], "PROTOCOL_UNKNOWN")
        self.assertIn("BARRIER_OBSERVATION_UNKNOWN", {f["code"] for f in coh.check_barrier(dict(kind="full", targets=["L0"]))})
        self.assertEqual(coh.check_barrier(dict(kind="full", targets=["L0"], observationOrder="global")), [])

    def test_injected_conflicting_expectation_flagged(self):
        a = dict(match=dict(ops=["evict", "snoop"], relation="same_line"), outcome="A", anchors=["x"])
        res = exp.explore(dict(profile="p1", snapshot="s1", operations=list(exp.OPERATIONS), expectations=[a, dict(a, outcome="B")]))
        hit = [i for i in res["items"] if i["ops"] == ["evict", "snoop"] and i["relation"] == "same_line"]
        self.assertTrue(hit and all(i["expectationConflict"] and i["expected"] == "unknown" for i in hit))

    def test_single_expectation_not_flagged_as_conflict(self):
        a = dict(match=dict(ops=["evict", "snoop"], relation="same_line"), outcome="A", anchors=["x"])
        res = exp.explore(dict(profile="p1", snapshot="s1", operations=list(exp.OPERATIONS), expectations=[a]))
        hit = [i for i in res["items"] if i["ops"] == ["evict", "snoop"] and i["relation"] == "same_line"]
        self.assertTrue(hit and all(not i["expectationConflict"] for i in hit))

    def test_read_view_shows_detection_with_evidence(self):
        def ls(agent, state):
            return dict(kind="LineState", id=agent, lineRef="L0", agentRef=agent, stateRef=state, **S)
        bad = view.read_view("s1", "p1", [ls("a0", "W"), ls("a1", "W")], model())
        inv = bad["analysis"]["lineCoherence"]["invariants"][0]
        self.assertEqual((inv["status"], inv["invariant"], inv["lineRef"], inv["agents"]),
                         ("violation", "INV-W", "L0", ["a0", "a1"]))
        good = view.read_view("s1", "p1", [ls("a0", "W"), ls("a1", "R")], model())
        self.assertEqual(good["analysis"]["lineCoherence"]["invariants"][0]["status"], "pass")
        self.assertEqual(view.read_view("s1", "p1", [ls("a0", "W")])["analysis"]["status"], "unknown")


class AT03NoConfusion(unittest.TestCase):
    def test_unknown_undefined_out_of_scope_distinct(self):
        unknown = coh.check_invariants(model(), rows("W", "U"))[0]["status"]
        undefined = coh.check_operation(model(), dict(kind="evict", lineRef="L", phase="req", permissionEffects=[],
                                                      dataSourceRule="x"), "W")[0]["status"]
        res = exp.explore(dict(profile="p1", snapshot="s1", operations=["read"],
                               exclusions=[dict(match=dict(modifier="agent_reset"), reason="r", anchors=["a"])]))
        scope = next(i["status"] for i in res["items"] if i["modifier"] == "agent_reset")
        self.assertEqual(len({unknown, undefined, scope}), 3)
        self.assertEqual((unknown, undefined, scope), ("unknown", "undefined", "out_of_scope"))

    def test_absent_field_is_unknown_not_zero_or_false(self):
        r = view.line_state_table([dict(id="a", lineRef="L0", agentRef="A", **S)], "s1", "p1")[0]["rows"][0]
        self.assertEqual((r["dirty"], r["owner"]), ("unknown", "unknown"))
        r = view.line_state_table([dict(id="a", lineRef="L0", agentRef="A", dirty=False, owner=False, **S)], "s1", "p1")[0]["rows"][0]
        self.assertEqual((r["dirty"], r["owner"]), (False, False))

    def test_unlisted_outcome_unknown_not_pass(self):
        lit = dict(allowedOutcomes=["r=1"], forbiddenOutcomes=["r=2"])
        self.assertEqual(coh.judge_outcome(lit, "r=1")["status"], "pass")
        self.assertEqual(coh.judge_outcome(lit, "r=9")["status"], "unknown")

    def test_not_adopted_invariant_not_judged(self):
        m = model(invariants=[dict(id="I", kind="single_writer")])
        self.assertEqual(coh.check_invariants(m, rows("W", "W"))[0]["status"], "unknown")


class AT04BidirectionalNavigation(unittest.TestCase):
    def test_core_view_carries_source_anchor(self):
        rec = dict(id="a", lineRef="L0", agentRef="A", sourceAnchorRefs=["spec#1"], **S)
        r = view.line_state_table([rec], "s1", "p1")[0]["rows"][0]
        self.assertEqual(r["sourceAnchorRefs"], ["spec#1"])

    def test_core_view_without_anchor_carries_no_spec_target(self):
        rec = dict(id="a", lineRef="L0", agentRef="A", **S)
        r = view.line_state_table([rec], "s1", "p1")[0]["rows"][0]
        self.assertEqual(r["sourceAnchorRefs"], "unknown")

    def test_gui_navigation_exists(self):
        panel = (ROOT / "viewer" / "features" / "contracts" / "coherency-contract.mjs").read_text(encoding="utf-8")
        self.assertIn("row.sourceAnchorRefs", panel)

    def test_reverse_navigation_rtl_pattern_to_spec(self):
        script = """
import assert from 'node:assert/strict';
import {coherencyItemsForAnchor as lookup} from './viewer/features/contracts/coherency-contract.mjs';
const view={lines:[{rows:[{recordId:'L',sourceAnchorRefs:['rtl','spec']}]}],
  timeline:[{ordered:[{recordId:'T',sourceAnchorRefs:['pattern','spec']}]}]};
assert.deepEqual(lookup(view,'rtl'),[{kind:'line-state',id:'L'}]);
assert.deepEqual(lookup(view,'pattern'),[{kind:'timeline',id:'T'}]);
assert.deepEqual(lookup(view,'spec'),[{kind:'line-state',id:'L'},{kind:'timeline',id:'T'}]);
assert.deepEqual(lookup(view,'missing'),[]);
"""
        subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True)


class AT05Staleness(unittest.TestCase):
    def test_snapshot_or_profile_change_invalidates(self):
        res = exp.explore(dict(profile="p1", snapshot="s1", operations=["read"]))
        self.assertTrue(exp.is_current(res, "p1", "s1"))
        self.assertFalse(exp.is_current(res, "p1", "s2"))
        self.assertFalse(exp.is_current(res, "p2", "s1"))

    def test_old_evidence_not_current_pass(self):
        lit = dict(id="L", allowedOutcomes=[dict(a=1)], **S)
        obs = [dict(id="o", outcome=dict(a=1), **S)]
        self.assertEqual(view.litmus_results(lit, obs, "s1", "p1")[0]["status"], "pass")
        for snap, prof in (("s2", "p1"), ("s1", "p2")):
            self.assertNotEqual(view.litmus_results(lit, obs, snap, prof)[0]["status"], "pass")
        t = view.line_state_table([dict(id="a", lineRef="L0", agentRef="A", stateRef="W", **S)], "s2", "p1")
        self.assertEqual(t[0]["rows"][0]["reason"], "stale_snapshot_or_profile")


class AT05AnalysisStaleness(unittest.TestCase):
    def test_stale_line_states_never_judged_pass(self):
        old = [dict(kind="LineState", id=a, lineRef="L0", agentRef=a, stateRef=s, **S)
               for a, s in (("a0", "W"), ("a1", "R"))]
        self.assertEqual(view.read_view("s1", "p1", old, model())["analysis"]["lineCoherence"]["invariants"][0]["status"], "pass")
        analysis = view.read_view("s2", "p2", old, model())["analysis"]
        self.assertEqual((analysis["status"], analysis["reason"]), ("unknown", "stale_snapshot_or_profile"))
        self.assertNotIn("lineCoherence", analysis)


class Sec7SameLineAndBarrier(unittest.TestCase):
    def test_same_line_write_and_eviction_detected_only_for_other_requester(self):
        w = dict(kind="write", lineRef="L0", requesterRef="a")
        self.assertEqual(coh.same_line_conflicts([w, dict(kind="evict", lineRef="L0", requesterRef="b")])["conflicts"], [(0, 1)])
        self.assertEqual(coh.same_line_conflicts([w, dict(kind="evict", lineRef="L0", requesterRef="a")])["conflicts"], [])
        self.assertEqual(coh.same_line_conflicts([w, dict(kind="evict", lineRef="L1", requesterRef="b")])["conflicts"], [])
        unknown = coh.same_line_conflicts([w, dict(kind="evict", lineRef="L0", requesterRef=None)])
        self.assertEqual((unknown["conflicts"], unknown["unknownRequester"]), ([], [(0, 1)]))

    def test_barrier_before_and_after_changes_ordering_but_not_line_conflict(self):
        ops = [dict(kind="write", lineRef="L0", requesterRef="a"), dict(kind="evict", lineRef="L0", requesterRef="b")]
        outcomes = [dict(r=1)]
        before = dict(id="LT", allowedOutcomes=[dict(r=1)], forbiddenOutcomes=[dict(r=0)],
                      barriers=[dict(id="B", kind="full", targets=["L0"])])
        after = dict(before, barriers=[dict(id="B", kind="full", targets=["L0"], observationOrder="global")])
        for lit, status in ((before, "unknown"), (after, "pass")):
            res = coh.analyze(model(), [], ops, lit, outcomes)
            self.assertEqual(res["memoryOrdering"]["status"], status)
            self.assertEqual(res["lineCoherence"]["conflicts"]["conflicts"], [(0, 1)])


class COHD01DoubleWriter(unittest.TestCase):
    def test_pair(self):
        self.assertEqual(coh.check_invariants(model(), rows("W", "R"))[0]["status"], "pass")
        res = coh.check_invariants(model(), rows("W", "W"))[0]
        self.assertEqual((res["status"], res["agents"]), ("violation", ["a0", "a1"]))


class COHD02EvictSnoopUndefined(unittest.TestCase):
    def test_pair(self):
        ok = dict(kind="snoop", lineRef="L", phase="req", permissionEffects=[], dataSourceRule="owner")
        self.assertEqual(coh.check_operation(model(), ok, "W"), [])
        res = coh.check_operation(model(), dict(ok, kind="evict"), "W")
        self.assertEqual([f["status"] for f in res], ["undefined"])
        self.assertEqual(res[0]["code"], "TRANSITION_UNDEFINED")


class COHD03DirtyDataSource(unittest.TestCase):
    def test_pair(self):
        ok = dict(kind="snoop", lineRef="L", phase="req", permissionEffects=[], dataSourceRule="owner")
        self.assertEqual(coh.check_operation(model(), ok, "W"), [])
        res = coh.check_operation(model(), {k: v for k, v in ok.items() if k != "dataSourceRule"}, "W")
        self.assertEqual([(f["code"], f["status"]) for f in res], [("DATA_SOURCE_UNKNOWN", "unknown")])


class COHD04BarrierObservation(unittest.TestCase):
    def test_pair(self):
        full = dict(id="B", kind="full", targets=["L0", "L1"], observationOrder="global")
        self.assertEqual(coh.check_barrier(full), [])
        for missing in ("kind", "targets", "observationOrder"):
            bad = {k: v for k, v in full.items() if k != missing}
            self.assertEqual(len(coh.check_barrier(bad)), 1, missing)


class COHD05DifferentLine(unittest.TestCase):
    def test_pair(self):
        w = lambda line, who: dict(kind="write", lineRef=line, requesterRef=who)
        self.assertEqual(coh.same_line_conflicts([w("L0", "a"), w("L1", "b")])["conflicts"], [])
        self.assertEqual(coh.same_line_conflicts([w("L0", "a"), w("L0", "b")])["conflicts"], [(0, 1)])
        res = exp.explore(dict(profile="p1", snapshot="s1", operations=["write"]))
        flags = {i["relation"]: i["sameLineConflict"] for i in res["items"] if i["ops"] == ["write", "write"]}
        self.assertEqual(flags, {"same_line": True, "different_line": False})


if __name__ == "__main__":
    unittest.main()
