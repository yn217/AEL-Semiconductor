from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from functional_coverage import aggregate, map_obligations, observation, plan_gap_candidates

D, I, P = "dg1", "tb.i0", "p"


def b(i, kind="normal", parent="X", at_least=1, **kw):
    return dict(id=i, parentRef=parent, kind=kind, atLeast=at_least, weight=1, **kw)


def m(i, hit=None, status="measured", digest=D, inst=I, run="R1"):
    return dict(runId=run, definitionDigest=digest, instanceRef=inst, binRef=i, hitCount=hit, status=status)


def agg(bins, ms, **kw):
    return aggregate(bins, ms, definition_digest=D, instance_ref=I, profile=P, **kw)


class FunctionalCoverageTest(unittest.TestCase):
    def test_mixed_runs_and_duplicate_definitions_cannot_produce_rate(self):
        result = agg([b('a'), b('b')], [m('a', 1, run='R1'), m('b', 1, run='R2')])
        self.assertIsNone(result['normal']['simpleBinRate'])
        self.assertEqual(result['normal']['unmeasured'], 2)
        with self.assertRaises(ValueError):
            agg([b('a'), b('a')], [m('a', 1)])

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


BINS = [dict(id="B1"), dict(id="B2", atLeast=2), dict(id="B3", kind="illegal")]
APPROVED = {i: dict(decision="approved", linkId=i, profileId=P, definitionDigest=D) for i in ("L1", "L2")}


def link(i, ob, b):
    return dict(id=i, obligationId=ob, binRef=b, profileId="p", definitionDigest=D)


def meas(b, hits, status="measured"):
    return dict(binRef=b, hitCount=hits, status=status, definitionDigest=D)


def run(links, ms, reviews=APPROVED, profile="p"):
    return map_obligations(links, BINS, ms, reviews, profile=profile, definition_digest=D)


class ObligationMappingTest(unittest.TestCase):
    def test_hit_is_not_verification(self):
        r = run([link("L1", "OB", "B1")], [meas("B1", 5)])["OB"]
        self.assertEqual(r["stimulusObserved"], "observed")
        self.assertFalse(r["verified"])
        self.assertEqual(r["expectedValueEvidence"], "not_established")

    def test_unapproved_link_not_counted(self):
        r = run([link("L1", "OB", "B1")], [meas("B1", 5)], reviews={})["OB"]
        self.assertEqual(r["stimulusObserved"], "unknown")
        self.assertEqual(r["bins"][0]["linkState"], "unapproved")

    def test_rejected_review(self):
        r = run([link("L1", "OB", "B1")], [meas("B1", 5)], reviews={"L1": dict(decision="rejected")})["OB"]
        self.assertEqual(r["bins"][0]["linkState"], "unapproved")

    def test_stale_digest_or_profile(self):
        stale = link("L1", "OB", "B1")
        stale["definitionDigest"] = "old"
        self.assertEqual(run([stale], [meas("B1", 1)])["OB"]["bins"][0]["linkState"], "stale")
        r = run([link("L1", "OB", "B1")], [meas("B1", 1)], profile="q")["OB"]
        self.assertEqual(r["bins"][0]["linkState"], "stale")

    def test_unmeasured_is_not_unreachable(self):
        cases = ((None, "unmeasured"), (meas("B1", None, "not_collected"), "not_collected"),
                 (meas("B1", None, "unsupported"), "unsupported"), (meas("B1", None, "weird"), "unknown"))
        for m, want in cases:
            self.assertEqual(observation(BINS[0], m), want)
        r = run([link("L1", "OB", "B1")], [])["OB"]
        self.assertEqual(r["stimulusObserved"], "unknown")

    def test_zero_null_and_at_least(self):
        self.assertEqual(observation(BINS[0], meas("B1", 0)), "zero")
        self.assertEqual(observation(BINS[0], meas("B1", None)), "unknown")
        self.assertEqual(observation(BINS[1], meas("B2", 1)), "below_goal")
        self.assertEqual(observation(BINS[1], meas("B2", 2)), "hit")
        self.assertEqual(observation(BINS[0], meas("B1", -1)), "unknown")
        self.assertEqual(observation(BINS[0], meas("B1", True)), "unknown")

    def test_illegal_and_undefined(self):
        self.assertEqual(observation(BINS[2], meas("B3", 9)), "excluded")
        self.assertEqual(observation(None, None), "undefined")

    def test_other_digest_measurement_ignored(self):
        m = meas("B1", 5)
        m["definitionDigest"] = "other"
        self.assertEqual(run([link("L1", "OB", "B1")], [m])["OB"]["bins"][0]["observation"], "unmeasured")

    def test_conflicting_scopes_and_stale_review(self):
        first = dict(meas("B1", 2), runId="R1", instanceRef="I")
        second = dict(meas("B1", 3), runId="R2", instanceRef="I")
        links = [link("L1", "OB", "B1")]
        self.assertEqual(run(links, [first, second])["OB"]["stimulusObserved"], "unknown")
        reviews = {"L1": dict(decision="approved", definitionDigest="old")}
        self.assertEqual(run(links, [first], reviews)["OB"]["bins"][0]["linkState"], "stale")

    def test_partial_hit_unknown_and_all_zero(self):
        r = run([link("L1", "OB", "B1"), link("L2", "OB", "B2")], [meas("B1", 3), meas("B2", 0)])["OB"]
        self.assertEqual(r["stimulusObserved"], "unknown")
        r = run([link("L1", "OB", "B1")], [meas("B1", 0)])["OB"]
        self.assertEqual(r["stimulusObserved"], "unobserved")

    def test_plan_gap_candidates(self):
        req = [dict(obligationId="OB", binId="B1"), dict(obligationId="OB", binId="X")]
        got = plan_gap_candidates(req, {"B1"})
        self.assertEqual([(g["binId"], g["state"]) for g in got], [("X", "plan_gap_candidate")])
        self.assertFalse(got[0]["approved"])
        self.assertEqual({g["state"] for g in plan_gap_candidates(req, None)}, {"unknown"})


if __name__ == "__main__":
    unittest.main()
