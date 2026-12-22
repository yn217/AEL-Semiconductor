from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from functional_coverage import aggregate

D, I, P = "dg1", "tb.i0", "p"


def b(i, kind="normal", parent="X", at_least=1, **kw):
    return dict(id=i, parentRef=parent, kind=kind, atLeast=at_least, weight=1, **kw)


def m(i, hit=None, status="measured", digest=D, inst=I, run="R1"):
    return dict(runId=run, definitionDigest=digest, instanceRef=inst, binRef=i, hitCount=hit, status=status)


def agg(bins, ms, **kw):
    return aggregate(bins, ms, definition_digest=D, instance_ref=I, profile=P, **kw)


class FunctionalCoverageTest(unittest.TestCase):
    def test_v57_cross_fixture(self):
        bins = [b("c1", parent="CR"), b("c2", parent="CR"), b("c3", parent="CR"), b("c4", parent="CR"),
                b("c5", parent="CR"), b("c6", "ignore", parent="CR")]
        ms = [m("c1", 3), m("c2", 1), m("c3", 7), m("c4", 0), m("c5", status="not_collected"), m("c6", 9)]
        r = agg(bins, ms)
        self.assertEqual((r["normal"]["denominator"], r["normal"]["knownCovered"], r["normal"]["unmeasured"]), (5, 3, 1))
        self.assertIsNone(r["normal"]["simpleBinRate"])
        self.assertEqual(r["normal"]["rateStatus"], "undetermined")
        self.assertEqual(r["ignore"]["count"], 1)
        zero = next(x for x in r["bins"] if x["binRef"] == "c4")
        self.assertEqual((zero["state"], zero["hitCount"]), ("zero_hit", 0))

    def test_final_rate_when_all_measured(self):
        r = agg([b("a"), b("b")], [m("a", 1), m("b", 0)])
        self.assertEqual(r["normal"]["simpleBinRate"], 50.0)
        self.assertEqual(r["normal"]["rateStatus"], "final")

    def test_at_least_boundary(self):
        r = agg([b("a", at_least=3), b("b", at_least=3)], [m("a", 2), m("b", 3)])
        states = {x["binRef"]: x["state"] for x in r["bins"]}
        self.assertEqual(states, {"a": "below_goal", "b": "covered"})

    def test_undefined_at_least_is_unknown(self):
        r = agg([b("a", at_least=None)], [m("a", 5)])
        self.assertEqual(r["bins"][0]["state"], "unmeasured")
        self.assertIsNone(r["normal"]["simpleBinRate"])

    def test_illegal_hit_is_separate_diagnostic(self):
        r = agg([b("a"), b("x", "illegal")], [m("a", 1), m("x", 2)])
        self.assertEqual(r["normal"]["denominator"], 1)
        self.assertEqual(r["illegal"]["hits"], [{"binRef": "x", "hitCount": 2}])
        self.assertEqual(r["normal"]["simpleBinRate"], 100.0)

    def test_missing_measurement_is_not_zero(self):
        r = agg([b("a")], [])
        self.assertEqual(r["bins"][0]["hitCount"], None)
        self.assertEqual(r["normal"]["unmeasured"], 1)

    def test_invalid_and_null_hit_counts(self):
        r = agg([b("a"), b("c"), b("d")], [m("a", None), m("c", -1), m("d", True)])
        self.assertEqual(r["normal"]["unmeasured"], 3)

    def test_other_digest_or_instance_rejected(self):
        r = agg([b("a")], [m("a", 1, digest="old"), m("a", 1, inst="tb.i1")])
        self.assertEqual(len(r["rejectedMeasurements"]), 2)
        self.assertEqual(r["normal"]["unmeasured"], 1)

    def test_undefined_bin_measurement_not_invented(self):
        r = agg([b("a")], [m("a", 1), m("ghost", 4)])
        self.assertEqual(r["normal"]["denominator"], 1)
        self.assertEqual(r["rejectedMeasurements"][0]["reason"], "undefined_bin")

    def test_duplicate_measurements_not_merged(self):
        r = agg([b("a")], [m("a", 1, run="R1"), m("a", 5, run="R2")])
        self.assertEqual(r["bins"][0]["reason"], "conflicting_measurements")
        self.assertEqual(r["normal"]["knownCovered"], 0)

    def test_unknown_kind_blocks_final_rate(self):
        r = agg([b("a"), b("z", "weird")], [m("a", 1), m("z", 1)])
        self.assertEqual(r["unclassifiedBins"], ["z"])
        self.assertIsNone(r["normal"]["simpleBinRate"])

    def test_tool_reported_kept_raw_and_separate(self):
        raw = {"percent": 87.5, "goal": 90, "merge": "tool-x"}
        r = agg([b("a")], [m("a", 1)], tool_reported=raw)
        self.assertIs(r["toolReported"], raw)
        self.assertEqual(r["normal"]["simpleBinRate"], 100.0)

    def test_empty_normal_has_no_rate(self):
        r = agg([b("x", "ignore")], [m("x", 1)])
        self.assertIsNone(r["normal"]["simpleBinRate"])
        self.assertEqual(r["normal"]["rateStatus"], "undetermined")


if __name__ == "__main__":
    unittest.main()
