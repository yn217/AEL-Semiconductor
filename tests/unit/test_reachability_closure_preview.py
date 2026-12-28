"""Fixed finite transition controls for EXT-128 closure preview."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.reachability_closure_preview import reach_with_closure


def fixture(bound=2, target="n == 3", **changes):
    model = dict(states={"n": dict(type="Int", min=0, max=3)}, inputs={},
                 initial=["n == 0"],
                 transition=["(n < 2 && next_n == n + 1) || (n >= 2 && next_n == n)"],
                 domainRef="clk", sourceLayer="spec_model", assumptionRefs=[])
    model.update(changes)
    task = dict(id="T", kind="reachability", snapshotId="S", profileId="P", modelDigest="D",
                queryExprRef="Q", transitionModelRef="M", bound=bound, timeoutMs=10000,
                resourceLimit=10000, adapterVersion="v1", assumptions=[],
                boundSourceAnchorRefs=["spec#L1"])
    return task, {"Q": target}, {"M": model}


class ClosurePreviewTest(unittest.TestCase):
    def test_reachable_and_bounded_and_closed(self):
        reachable = reach_with_closure(*fixture(target="n == 2"))
        self.assertEqual(reachable["status"], "reachable_model")
        bounded = reach_with_closure(*fixture(bound=1))
        self.assertEqual((bounded["status"], bounded["closureDiagnostic"]),
                         ("bounded_no_witness", "frontier_beyond_bound"))
        closed = reach_with_closure(*fixture())
        self.assertEqual((closed["status"], closed["reachableStateCount"]), ("unreachable_proven_scoped", 3))
        self.assertTrue(closed["closureComplete"])
        self.assertFalse(closed["exclusionAllowed"])
        self.assertFalse(closed["independentlyChecked"])
        self.assertEqual(closed["boundSourceAnchorRefs"], ["spec#L1"])
        self.assertNotEqual(closed["closureInputDigest"], bounded["closureInputDigest"])

    def test_empty_initial_and_undefined_transition(self):
        result = reach_with_closure(*fixture(initial=["n == 9"]))
        self.assertEqual((result["status"], result["closureDiagnostic"]), ("unknown", "initial_set_empty"))
        result = reach_with_closure(*fixture(transition=[]))
        self.assertEqual(result["status"], "unknown")

    def test_dead_end_is_diagnosed(self):
        result = reach_with_closure(*fixture(transition=["n < 0 && next_n == n"]))
        self.assertEqual(result["status"], "unreachable_proven_scoped")
        self.assertEqual([d["code"] for d in result["closureDiagnostics"] if d["code"] == "DEAD_END"],
                         ["DEAD_END"])

    def test_timeout_and_assumptions(self):
        task, expressions, models = fixture()
        task["resourceLimit"] = 1
        self.assertEqual(reach_with_closure(task, expressions, models)["status"], "timeout")
        task, expressions, models = fixture()
        task["assumptions"] = [dict(id="A", exprRef="AEX", origin="spec",
                                    sourceAnchorRefs=["spec#L2"], reviewState="approved")]
        expressions["AEX"] = "n == 0"
        result = reach_with_closure(task, expressions, models)
        self.assertFalse(result["assumptions"][0]["used"])
        models["M"]["assumptionRefs"] = ["A"]
        task["assumptions"][0]["reviewState"] = "proposed"
        result = reach_with_closure(task, expressions, models)
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(result["assumptions"][0]["used"])


if __name__ == "__main__":
    unittest.main()
