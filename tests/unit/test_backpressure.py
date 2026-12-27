import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backpressure import comb_loops, handshake_state, trace_pressure


def E(a, b, k="comb", **kw):
    return {"from": a, "to": b, "kind": k, **kw}


class HandshakeTest(unittest.TestCase):
    def test_states(self):
        self.assertEqual(handshake_state(True, False), "stalled")
        self.assertEqual(handshake_state(True, True), "transfer")
        self.assertEqual(handshake_state(False, False), "idle")
        self.assertEqual(handshake_state(True, None), "unknown")
        self.assertEqual(handshake_state(None, False), "unknown")
        with self.assertRaises(ValueError):
            handshake_state(1, 0)


class TraceTest(unittest.TestCase):
    def test_sequential_cycle_is_not_combinational(self):
        result = trace_pressure([E("a", "b"), E("b", "a", "sequential")], "a", True)
        self.assertEqual(result["cycles"], [["a", "b"]])
        self.assertEqual(result["combinationalLoops"], [])
        result = trace_pressure([E("a", "b"), E("b", "a")], "a", True)
        self.assertEqual(result["combinationalLoops"], [["a", "b"]])

    chain = [E("out_ready", "fifo_full", "capacity"), E("fifo_full", "in_ready"),
             E("in_ready", "up_ready", "sequential")]

    def test_stall_and_no_stall(self):
        r = trace_pressure(self.chain, "out_ready", True)
        self.assertEqual([x["to"] for x in r["reached"]], ["fifo_full", "in_ready", "up_ready"])
        self.assertEqual([x["hold"] for x in r["reached"]], ["buffer_space", "none", "register"])
        self.assertEqual({x["status"] for x in r["reached"]}, {"propagates"})
        n = trace_pressure(self.chain, "out_ready", False)
        self.assertEqual({x["hold"] for x in n["reached"]}, {None})
        self.assertEqual({x["status"] for x in n["reached"]}, {"possible"})

    def test_loop_terminates(self):
        r = trace_pressure([E("a", "b"), E("b", "a"), E("a", "a")], "a", True)
        self.assertEqual([x["to"] for x in r["reached"]], ["b"])
        self.assertEqual(r["status"], "complete")

    def test_unknown_and_conservative(self):
        r = trace_pressure([E("a", "b", certainty="unknown"), E("a", "c", certainty="conservative")], "a", True)
        self.assertEqual({x["to"]: x["status"] for x in r["reached"]}, {"b": "unknown", "c": "possible"})

    def test_axi_aw_stall_path_retains_conditions_and_stops_without_stall(self):
        # Synthetic edges derived from REQ-AWA-001/002. The state transition
        # crosses an edge, so this path is not a combinational dependency.
        edges = [
            E("target.AWREADY", "target.AW_handshake", guardRef="target.AWVALID",
              eventRelationRef="same_edge"),
            E("target.AW_handshake", "phase.AW_PENDING", "sequential",
              holdCondition="AW_PENDING and target.AWVALID and not target.AWREADY",
              guardRef="REQ-AWA-002", eventRelationRef="next_edge"),
            E("phase.AW_PENDING", "initiator.AWREADY", guardRef="REQ-AWA-001"),
        ]
        stalled = trace_pressure(edges, "target.AWREADY", True,
                                 domains={n: "clk" for n in
                                          ("target.AWREADY", "target.AW_handshake",
                                           "phase.AW_PENDING", "initiator.AWREADY")})
        self.assertEqual(stalled["endpoints"], ["initiator.AWREADY"])
        self.assertEqual(stalled["reached"][1]["hold"], "register")
        self.assertIn("not target.AWREADY", stalled["reached"][1]["holdCondition"])
        self.assertEqual(stalled["reached"][1]["eventRelationRef"], "next_edge")
        clear = trace_pressure(edges, "target.AWREADY", False)
        self.assertEqual(clear["endpoints"], ["initiator.AWREADY"])
        self.assertTrue(all(r["hold"] is None and r["holdCondition"] is None
                            and r["status"] == "possible" for r in clear["reached"]))

    def test_unknown_path_and_missing_domain_do_not_propagate(self):
        edges = [E("a", "b", certainty="unknown"), E("b", "c")]
        result = trace_pressure(edges, "a", True)
        self.assertEqual(result["status"], "partial")
        self.assertEqual([r["to"] for r in result["reached"]], ["b"])
        self.assertEqual(result["boundary"][0]["reason"], "unknown_dependency")
        missing = trace_pressure([E("a", "b")], "a", True, domains={"a": "clk"})
        self.assertEqual(missing["boundary"][0]["reason"], "domain_boundary")
        self.assertEqual(missing["reached"], [])

    def test_cycles_and_conservative_paths_remain_visible(self):
        result = trace_pressure([E("a", "b", certainty="conservative"), E("b", "c"),
                                 E("c", "b", "sequential")], "a", True)
        self.assertEqual(result["cycles"], [["b", "c"]])
        self.assertEqual(result["reached"][1]["pathCertainty"], "conservative")
        self.assertEqual(result["reached"][1]["status"], "possible")
        with self.assertRaises(ValueError):
            trace_pressure([], "a", True, max_nodes=0)

    def test_domain_boundary_not_expanded(self):
        edges = [E("a", "b"), E("b", "c", "cdc"), E("c", "d"), E("a", "e")]
        r = trace_pressure(edges, "a", True, domains={"a": "x", "b": "x", "c": "y", "d": "y", "e": "z"})
        self.assertEqual([x["to"] for x in r["reached"]], ["b"])
        self.assertEqual({x["to"] for x in r["boundary"]}, {"c", "e"})

    def test_budget_partial_and_invalid(self):
        edges = [E(f"n{i}", f"n{i+1}") for i in range(10)]
        r = trace_pressure(edges, "n0", True, max_nodes=3)
        self.assertEqual(r["status"], "partial")
        self.assertLessEqual(len(r["reached"]), 2)
        with self.assertRaises(ValueError):
            trace_pressure([E("a", "b", "bogus")], "a", True)
        self.assertEqual(trace_pressure([], "a", True)["reached"], [])


class LoopTest(unittest.TestCase):
    def test_comb_scc_only(self):
        r = comb_loops([E("a", "b"), E("b", "c"), E("c", "a"), E("x", "y"),
                        E("y", "x", "sequential"), E("s", "s")])
        self.assertEqual(r["loops"], [["a", "b", "c"], ["s"]])

    def test_none_and_budget(self):
        self.assertEqual(comb_loops([E("a", "b")])["loops"], [])
        self.assertEqual(comb_loops([E("a", "b")] * 3, limit=2)["status"], "partial")


if __name__ == "__main__":
    unittest.main()
