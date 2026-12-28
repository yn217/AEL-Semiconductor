"""#379: independent docs/52 oracles on isolated synthetic records."""
import unittest

from sael.core import coherency_contract as c, coherency_view as view

S = dict(snapshotId="S", profileId="P")


def model(**kw):
    return dict(dict(S, protocolRef="PROTO", lineBytes=64, agentRefs=["A", "B"],
                     stateRefs=[dict(id="W", permission="write"), dict(id="R", permission="read")],
                     invariants=[dict(id="INV", kind="single_writer", adopted=True)],
                     transitions=[{"from": "W", "on": "snoop", "phase": "req", "to": "R"}]), **kw)


def line(agent, state, ref="L"):
    return dict(S, lineRef=ref, agentRef=agent, stateRef=state)


class Coherency379(unittest.TestCase):
    def test_52_at_01_normal_and_boundary(self):
        for size, expected in ((1, "valid"), (64, "valid"), (0, "invalid")):
            codes = [f["code"] for f in c.check_model(model(lineBytes=size))]
            self.assertEqual("BAD_LINE_BYTES" in codes, expected == "invalid")
        for states, expected in ((("W", "R"), "pass"), (("R", "R"), "pass"), (("W", "W"), "violation")):
            self.assertEqual(c.check_invariants(model(), [line("A", states[0]), line("B", states[1])])[0]["status"], expected)

    def test_52_at_02_injected_conflict_has_evidence(self):
        ok = c.check_invariants(model(), [line("A", "W"), line("B", "R")])[0]
        bad = c.check_invariants(model(), [line("A", "W"), line("B", "W")])[0]
        self.assertEqual(ok["status"], "pass")
        self.assertEqual((bad["status"], bad["invariant"], bad["lineRef"], bad["agents"]),
                         ("violation", "INV", "L", ["A", "B"]))

    def test_52_at_03_unknown_undefined_and_exclusion(self):
        op = dict(kind="evict", lineRef="L", phase="req", permissionEffects=[], dataSourceRule="owner")
        self.assertEqual(c.check_operation(model(), op, "W")[0]["status"], "undefined")
        self.assertEqual(c.check_invariants(model(), [line("A", "W")])[0]["status"], "unknown")
        from sael.analysis import coherency_exploration as exp
        result = exp.explore(dict(snapshot="S", profile="P", operations=["read"],
                                  exclusions=[dict(match=dict(modifier="agent_reset"), reason="out of fixture", anchors=["SPEC"])]))
        self.assertTrue(any(i["status"] == "out_of_scope" for i in result["items"]))

    def test_52_at_05_old_observations_are_not_current_passes(self):
        lit = dict(S, id="LIT", allowedOutcomes=[dict(r=1)], forbiddenOutcomes=[dict(r=0)])
        observations = [dict(S, id="OBS", outcome=dict(r=1))]
        self.assertEqual(view.litmus_results(lit, observations, "S", "P")[0]["status"], "pass")
        for snap, profile in (("S2", "P"), ("S", "P2")):
            self.assertEqual(view.litmus_results(lit, observations, snap, profile)[0]["status"], "unknown")

    def test_coh_d01_single_write_permission(self):
        result = c.check_invariants(model(), [line("A", "W"), line("B", "W")])[0]
        self.assertEqual(result["status"], "violation")
        self.assertEqual(c.check_invariants(model(), [line("A", "W"), line("B", "R")])[0]["status"], "pass")

    def test_coh_d02_eviction_and_snoop(self):
        op = dict(kind="snoop", lineRef="L", phase="req", permissionEffects=[], dataSourceRule="owner")
        self.assertEqual(c.check_operation(model(), op, "W"), [])
        self.assertEqual(c.check_operation(model(), dict(op, kind="evict"), "W")[0]["code"], "TRANSITION_UNDEFINED")

    def test_coh_d03_dirty_data_source(self):
        op = dict(kind="evict", lineRef="L", phase="req", permissionEffects=[], dataSourceRule="unknown")
        self.assertEqual(c.check_operation(model(), op)[0]["code"], "DATA_SOURCE_UNKNOWN")
        self.assertEqual(c.check_operation(model(), dict(op, dataSourceRule="owner")), [])

    def test_coh_d04_barrier_observation(self):
        barrier = dict(id="B", kind="full", targets=["L"], observationOrder="global")
        self.assertEqual(c.check_barrier(barrier), [])
        self.assertEqual(c.check_barrier(dict(barrier, observationOrder="unknown"))[0]["code"],
                         "BARRIER_OBSERVATION_UNKNOWN")

    def test_coh_d05_different_lines_do_not_conflict(self):
        write = dict(kind="write", lineRef="L", requesterRef="A")
        evict = dict(kind="evict", lineRef="L", requesterRef="B")
        self.assertEqual(c.same_line_conflicts([write, evict])["conflicts"], [(0, 1)])
        self.assertEqual(c.same_line_conflicts([write, dict(evict, lineRef="OTHER")])["conflicts"], [])


if __name__ == "__main__":
    unittest.main()
