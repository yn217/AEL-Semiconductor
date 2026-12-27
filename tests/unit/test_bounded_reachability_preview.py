import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from sael.analysis.bounded_reachability_preview import preview_reachability


def fixture():
    task = dict(id="T", kind="reachability", snapshotId="S1", profileId="P1",
                modelDigest="m", queryExprRef="target", transitionModelRef="tm",
                bound=5, assumptions=[], timeoutMs=5000, resourceLimit=100000, adapterVersion="a1")
    model = dict(stateRefs={"s": dict(type="Int", min=0, max=3)}, inputRefs={},
                 initialPredicate=["s == 0"], transitionPredicate=[
                     "(s == 0 && next_s == 1) || (s == 1 && next_s == 2)"],
                 domainRef="clk", assumptionRefs=[], sourceLayer="spec",
                 snapshotId="S1", profileId="P1")
    return task, {"target": "s == 2"}, {"tm": model}


class BoundedReachabilityPreviewTest(unittest.TestCase):
    def test_terminal_short_path_and_bound(self):
        task, expressions, models = fixture()
        got = preview_reachability(task, expressions, models)
        self.assertEqual(got["status"], "witness")
        self.assertEqual([(w["time"], w["value"]) for w in got["witness"]], [(0, 0), (1, 1), (2, 2)])
        self.assertFalse(got["executionEvidence"])
        self.assertEqual(preview_reachability(dict(task, bound=1), expressions, models)["status"],
                         "bounded_no_witness")
        self.assertEqual(preview_reachability(dict(task, bound=0), {"target": "s == 0"}, models)["status"],
                         "witness")
        self.assertEqual(preview_reachability(task, {"target": "s == 3"}, models)["status"],
                         "bounded_no_witness")  # no implicit transition from 2

    def test_undefined_and_mismatched_models_are_unknown(self):
        task, expressions, models = fixture()
        for field in ("initialPredicate", "transitionPredicate"):
            model = {k: v for k, v in models["tm"].items() if k != field}
            got = preview_reachability(task, expressions, {"tm": model})
            self.assertEqual(got["status"], "unknown", field)
            self.assertIsNone(got["witness"])
        for field in ("snapshotId", "profileId"):
            model = dict(models["tm"], **{field: "other"})
            self.assertEqual(preview_reachability(task, expressions, {"tm": model})["status"], "unknown")
        self.assertEqual(preview_reachability(task, expressions, models, cancel=lambda: True)["status"],
                         "unknown")


if __name__ == "__main__":
    unittest.main()
