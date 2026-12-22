from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from functional_coverage import map_obligations, observation, plan_gap_candidates

D = "dg1"
BINS = [dict(id="B1"), dict(id="B2", atLeast=2), dict(id="B3", kind="illegal")]
APPROVED = {"L1": dict(decision="approved"), "L2": dict(decision="approved")}


def link(i, ob, b):
    return dict(id=i, obligationId=ob, binRef=b, profileId="p", definitionDigest=D)


def meas(b, hits, status="measured"):
    return dict(binRef=b, hitCount=hits, status=status, definitionDigest=D)


def run(links, ms, reviews=APPROVED, profile="p"):
    return map_obligations(links, BINS, ms, reviews, profile=profile, definition_digest=D)


class FunctionalCoverageTest(unittest.TestCase):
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
        self.assertEqual(observation(BINS[1], meas("B2", 1)), "zero")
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
