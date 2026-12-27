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
