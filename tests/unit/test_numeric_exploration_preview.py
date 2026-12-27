from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from sael.analysis.numeric_exploration_preview import preview_numeric


def fixture():
    spec = dict(snapshotId="S1", version="v1", operand=dict(width=8, signed=True),
                result=dict(width=8, signed=True), operation="sum_of_products",
                overflowPolicy="saturate", accumulateLengths=[4], rounding=dict(shift=1, mode="nearest_even"),
                lanes=2, sourceAnchors=["A"], obligationMap={"overflow": ["OB-1"]},
                profiles={"P": {}}, pipeline=dict(stallRule=dict(hold=True, tag="held")))
    model = SimpleNamespace(snapshot_id="S1", profile="P", by_kind={"VerificationObligation": [
        dict(id="OB-1", profileId="P")]})
    return spec, model


def run(spec, model, **extra):
    return preview_numeric(spec, model, snapshot_id="S1", profile_id="P", version="v1",
                           table_id="T", **extra)


class NumericExplorationPreviewTest(unittest.TestCase):
    def test_registration_and_budget_preserve_unknowns(self):
        spec, model = fixture()
        result = run(spec, model, row_budget=2)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(len(result["rows"]), 2)
        self.assertTrue(result["pendingRowIds"])
        self.assertTrue(result["mapping"]["mapped"])
        self.assertFalse(result["behaviorVerified"])
        self.assertTrue(all(not r["verified"] for r in result["rows"]))
        self.assertTrue(all(c["explorationState"] == "unexplored" for c in result["candidates"]))
        values = [c["expectations"]["value"]["value"] for c in result["candidates"]
                  if c["kind"] == "rounding_tie" and c["scope"]["input"] == 3]
        self.assertEqual(values, [2])

    def test_stale_and_excluded_are_distinct(self):
        spec, model = fixture()
        self.assertEqual(run(dict(spec, version="v2"), model)["status"], "stale")
        self.assertEqual(run(spec, SimpleNamespace(snapshot_id="S2", profile="P"))["status"], "stale")
        spec["outOfScope"] = [dict(kind="mask_lane", reason="not applicable to this profile")]
        result = run(spec, model)
        self.assertTrue(result["mapping"]["outOfScope"])
        self.assertTrue(all(c["reason"] for c in result["candidates"]
                            if c["explorationState"] == "out_of_scope"))
        self.assertEqual(run(spec, model, row_budget=0)["status"], "error")


if __name__ == "__main__":
    unittest.main()
