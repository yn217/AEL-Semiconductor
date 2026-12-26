"""docs/57 acceptance (V57-AT-*, FCOV-D*) against independent hand-computed oracles.

Expected values are written from the spec text, not copied from aggregate() output.
Items whose behaviour is not implemented fail on purpose (no skip/xfail).
"""
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import functional_coverage as fc

D, I, P = "dg1", "tb.i0", "profA"


def b(i, kind="normal", parent="CR", at_least=1):
    return dict(id=i, parentRef=parent, kind=kind, atLeast=at_least, weight=1)


def m(i, hit=None, status="measured", digest=D, inst=I, run="R1", **kw):
    return dict(runId=run, definitionDigest=digest, instanceRef=inst, binRef=i, hitCount=hit, status=status, **kw)


def agg(bins, ms, digest=D, **kw):
    return fc.aggregate(bins, ms, definition_digest=digest, instance_ref=I, profile=P, **kw)


def cross_fixture():
    # 2x3 cross: 1 ignore, 1 not_collected, 3 hit, 1 zero
    bins = [b("c1"), b("c2"), b("c3"), b("c4"), b("c5"), b("c6", "ignore")]
    ms = [m("c1", 3), m("c2", 1), m("c3", 7), m("c4", 0), m("c5", status="not_collected"), m("c6", 9)]
    return bins, ms


def oracle_case(case_id):
    data = json.loads((ROOT / "tests/contracts/verification-evidence-oracles.json").read_text(encoding="utf-8"))
    return next(c for c in data["cases"] if c["id"] == case_id)


class FcovDetailTest(unittest.TestCase):
    def test_d01_ignore_excluded_from_denominator(self):
        r = agg(*cross_fixture())
        self.assertEqual(r["normal"]["denominator"], 5)
        self.assertEqual(r["ignore"]["count"], 1)
        bins, ms = cross_fixture()
        bins[5]["kind"] = "normal"
        self.assertEqual(agg(bins, ms)["normal"]["denominator"], 6)

    def test_d02_no_final_rate_with_unmeasured(self):
        exp = oracle_case("FCOV-D02")["expected"]
        r = agg(*cross_fixture())
        self.assertEqual((r["normal"]["denominator"], r["normal"]["knownCovered"], r["normal"]["unmeasured"]),
                         (exp["denominator"], exp["covered"], exp["unmeasured"]))
        self.assertIsNone(r["normal"]["simpleBinRate"])
        self.assertIsNone(exp["finalRate"])
        bins, ms = cross_fixture()
        ms[4] = m("c5", 2)
        self.assertEqual(agg(bins, ms)["normal"]["simpleBinRate"], 80.0)

    def test_d03_at_least_not_reached(self):
        case = oracle_case("FCOV-D03")
        at, hit = case["input"]["atLeast"], case["input"]["hitCount"]
        self.assertEqual(case["expected"]["covered"], False)
        r = agg([b("a", at_least=at)], [m("a", hit)])
        self.assertNotEqual(r["bins"][0]["state"], "covered")
        self.assertEqual(r["normal"]["knownCovered"], 0)
        r = agg([b("a", at_least=at)], [m("a", at)])
        self.assertEqual(r["bins"][0]["state"], "covered")

    def test_d04_illegal_hit_not_covered(self):
        r = agg([b("a"), b("x", "illegal")], [m("a", 1), m("x", 4)])
        self.assertEqual(r["normal"]["knownCovered"], 1)
        self.assertEqual(r["normal"]["denominator"], 1)
        self.assertEqual(r["illegal"]["hits"], [{"binRef": "x", "hitCount": 4}])
        r = agg([b("a"), b("x", "illegal")], [m("a", 1), m("x", 0)])
        self.assertEqual(r["illegal"]["hits"], [])

    def test_d05_coverage_hit_does_not_pass_checkpoint(self):
        r = agg([b("a")], [m("a", 5)])
        self.assertEqual(r["normal"]["rateStatus"], "final")
        self.assertNotEqual(fc.checkpoint_status(r, expectation_verified=False), "pass")
        self.assertNotEqual(fc.checkpoint_status(r), "pass")
        self.assertNotEqual(fc.checkpoint_status(r, expectation_verified=True), "pass")
        self.assertEqual(fc.checkpoint_status(r, expectation_verified=True), "unknown")
        undetermined = agg([b("a")], [])
        self.assertNotEqual(fc.checkpoint_status(undetermined, expectation_verified=False), "pass")

    def test_d06_definition_digest_mismatch_merge_rejected(self):
        self.assertTrue(hasattr(fc, "merge"), "merge not implemented")
        a = agg([b("a")], [m("a", 1)], digest=D)
        c = agg([b("a")], [m("a", 1, digest="dg2")], digest="dg2")
        with self.assertRaises(ValueError):
            fc.merge(a, c)
        ok = fc.merge(a, agg([b("a")], [m("a", 2, run="R2")], digest=D))
        self.assertEqual(ok["scope"]["definitionDigest"], D)

    def test_d06_merge_does_not_recompute_and_rejects_other_scope(self):
        a = agg([b("a")], [m("a", 1)])
        a2 = agg([b("a")], [m("a", 2, run="R2")])
        ok = fc.merge(a, a2)
        self.assertIsNone(ok["mergedRate"])
        self.assertEqual(ok["rateStatus"], "unknown")
        self.assertEqual(ok["inputs"], [a, a2])
        other_profile = fc.aggregate([b("a")], [], definition_digest=D, instance_ref=I, profile="profB")
        with self.assertRaises(ValueError):
            fc.merge(a, other_profile)
        other_inst = fc.aggregate([b("a")], [], definition_digest=D, instance_ref="tb.i1", profile=P)
        with self.assertRaises(ValueError):
            fc.merge(a, other_inst)
        with self.assertRaises(ValueError):
            fc.merge(a)


class V57AcceptanceTest(unittest.TestCase):
    def test_at01_independent_oracle(self):
        r = agg(*cross_fixture())
        self.assertEqual((r["normal"]["denominator"], r["normal"]["knownCovered"], r["normal"]["unmeasured"]),
                         (5, 3, 1))
        self.assertIsNone(r["normal"]["simpleBinRate"])
        self.assertEqual(r["normal"]["rateStatus"], "undetermined")
        states = {x["binRef"]: x["state"] for x in r["bins"]}
        self.assertEqual(states["c4"], "zero_hit")
        self.assertEqual(states["c5"], "unmeasured")

    def test_at01_fault_pair_changed_input_changes_result(self):
        bins, ms = cross_fixture()
        ms[3] = m("c4", 1)
        ms[4] = m("c5", 1)
        r = agg(bins, ms)
        self.assertEqual((r["normal"]["denominator"], r["normal"]["knownCovered"], r["normal"]["unmeasured"]),
                         (5, 5, 0))
        self.assertEqual(r["normal"]["simpleBinRate"], 100.0)
        self.assertEqual(r["normal"]["rateStatus"], "final")

    def test_at02_normal_measured_pair(self):
        r = agg([b("a"), b("z")], [m("a", 2), m("z", 0)])
        self.assertEqual({x["binRef"]: x["hitCount"] for x in r["bins"]}, {"a": 2, "z": 0})
        self.assertEqual({x["binRef"]: x["state"] for x in r["bins"]}, {"a": "covered", "z": "zero_hit"})
        self.assertEqual(r["rejectedMeasurements"], [])
        self.assertTrue(all(x.get("reason") not in ("missing", "unknown", "unsupported") for x in r["bins"]))

    def test_at02_missing_mismatch_unknown_distinguished(self):
        bins = [b("miss"), b("unk"), b("unsup"), b("mis")]
        ms = [m("unk", status="unknown"), m("unsup", status="unsupported"), m("mis", 1, digest="old")]
        r = agg(bins, ms)
        reasons = {x["binRef"]: x["reason"] for x in r["bins"]}
        self.assertEqual(reasons, {"miss": "missing", "unk": "unknown", "unsup": "unsupported", "mis": "missing"})
        self.assertEqual([x["reason"] for x in r["rejectedMeasurements"]], ["scope_mismatch"])
        self.assertTrue(all(x["hitCount"] is None for x in r["bins"]))

    def test_at03_bidirectional_navigation(self):
        links = [dict(fromId=a, toId=b, snapshotId=s, profileId=p) for a, b, s, p in
                 [("spec", "bin", "S", P), ("bin", "rtl", "S", P),
                  ("bin", "run", "S", P), ("bin", "other", "old", P),
                  ("bin", "foreign", "S", "other")]]
        for endpoint in ("spec", "rtl", "run"):
            self.assertEqual(fc.navigate(endpoint, links, snapshot_id="S", profile=P), ["bin"])
        self.assertEqual(fc.navigate("bin", links, snapshot_id="S", profile=P), ["rtl", "run", "spec"])

    def test_at04_other_snapshot_profile_not_mixed(self):
        r = agg([b("a"), b("c")], [m("a", 1, digest="old"), m("c", 1, inst="tb.i1")])
        self.assertEqual(r["normal"]["knownCovered"], 0)
        self.assertEqual(len(r["rejectedMeasurements"]), 2)
        r = agg([b("a")], [m("a", 1, profile="profB")])
        self.assertEqual(r["normal"]["knownCovered"], 0, "measurement of another profile was counted")
        self.assertEqual([x["reason"] for x in r["rejectedMeasurements"]], ["profile_mismatch"])
        self.assertEqual(r["bins"][0]["reason"], "missing")

    def test_at04_same_profile_counted(self):
        r = agg([b("a")], [m("a", 1, profile=P)])
        self.assertEqual(r["normal"]["knownCovered"], 1)
        self.assertEqual(r["rejectedMeasurements"], [])

    def test_at05_not_run_and_demo_not_counted(self):
        r = agg([b("a"), b("c")], [m("a", 1, status="not_run"), m("c", 1, status="demo")])
        self.assertEqual(r["normal"]["knownCovered"], 0)
        self.assertEqual({x["binRef"]: x["reason"] for x in r["bins"]}, {"a": "not_run", "c": "demo"})
        r = agg([b("a")], [m("a", 1, demo=True)])
        self.assertEqual(r["normal"]["knownCovered"], 0, "DEMO measurement was counted as actual")
        self.assertEqual(r["normal"]["rateStatus"], "undetermined")
        self.assertIsNone(r["normal"]["simpleBinRate"])

    def test_at05_demo_false_is_counted(self):
        r = agg([b("a")], [m("a", 1, demo=False)])
        self.assertEqual(r["normal"]["knownCovered"], 1)


if __name__ == "__main__":
    unittest.main()
