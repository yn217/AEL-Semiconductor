from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from solver_reachability import run_task
from bounded_solver import reach


class ReachFourStateGateTest(unittest.TestCase):
    def test_four_state_declaration_cannot_produce_two_state_witness(self):
        task = dict(id="T", kind="reachability", snapshotId="S", profileId="P", modelDigest="M",
                    assumptions=[], queryExprRef=["target"], transitionModelRef="TM",
                    bound=0, timeoutMs=2000, resourceLimit=1000, adapterVersion="a1")
        model = dict(states={"x": dict(type="Bits", width=1, fourState=True)}, inputs={},
                     initial=["x == x"], transition=[], domainRef="clk", assumptionRefs=[], sourceLayer="spec")
        result = run_task(task, {"target": "x == x"}, {"TM": model})
        self.assertEqual(result["status"], "unsupported")
        self.assertIsNone(result["witness"])
        self.assertIn("FOUR_STATE", [d["code"] for d in result["diagnostics"]])

    def test_direct_engine_checks_inputs_and_unknown_width_even_at_bound_zero(self):
        model = dict(states={"x": dict(type="Bool")}, inputs={"u": dict(type="Bits", width=1, state="four")},
                     initial=["x"], transition=["next_x == x"], target="x", bound=0)
        result = reach(model)
        self.assertEqual((result["status"], result["started"]), ("unsupported", False))
        self.assertEqual(result["diagnostics"][0]["role"], "input")
        model["inputs"]["u"] = dict(type="Bits")
        result = reach(model)
        self.assertEqual((result["status"], result["started"]), ("unknown", False))
        self.assertIsNone(result["witness"])
