from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from coverage_adapter import normalize_report


def bin_(i, kind="normal", at_least=1):
    return dict(id=i, parentRef="cp", kind=kind, atLeast=at_least, weight=1)


def hit(i, n, run="R1", digest="D"):
    return dict(runId=run, definitionDigest=digest, instanceRef="inst", binRef=i, status="measured", hitCount=n,
                toolMetricRefs=[])


def scope(bins, measurements, digest="D"):
    return dict(definitionDigest=digest, instanceRef="inst", bins=bins, measurements=measurements,
                toolReported=dict(percent=99.0))


def report(*scopes, **extra):
    return dict(dict(kind="coverage", snapshotId="S", profileId="p", runId="R1", tool="sim", provenance="tool",
                     scopes=list(scopes)), **extra)


def run(r):
    return normalize_report(r, "S", "p")


class CoverageAdapterTests(unittest.TestCase):
    def test_rate_is_recomputed_and_unmeasured_bins_withhold_it(self):
        bins = [bin_("a"), bin_("b"), bin_("c"), bin_("ig", "ignore")]
        out = run(report(scope(bins, [hit("a", 1), hit("b", 0)])))
        normal = out["scopes"][0]["normal"]
        self.assertEqual((normal["denominator"], normal["knownCovered"], normal["rateStatus"], normal["simpleBinRate"]),
                         (3, 1, "undetermined", None))
        self.assertEqual(out["scopes"][0]["toolReported"], dict(percent=99.0))
        full = run(report(scope(bins, [hit("a", 1), hit("b", 2), hit("c", 1)])))["scopes"][0]["normal"]
        self.assertEqual((full["rateStatus"], full["simpleBinRate"]), ("final", 100.0))

    def test_illegal_hits_and_atleast_are_not_counted_as_covered(self):
        out = run(report(scope([bin_("a", at_least=2), bin_("x", "illegal")], [hit("a", 1), hit("x", 3)])))
        s = out["scopes"][0]
        self.assertEqual(s["normal"]["knownCovered"], 0)
        self.assertEqual(s["illegal"]["hits"], [dict(binRef="x", hitCount=3)])

    def test_other_runs_and_digests_are_not_merged(self):
        out = run(report(scope([bin_("a")], [hit("a", 5, run="R2"), hit("a", 1, digest="D2")])))
        s = out["scopes"][0]
        self.assertEqual(s["normal"]["knownCovered"], 0)
        self.assertEqual(s["otherRuns"], ["R2"])
        self.assertEqual({r["reason"] for r in s["rejectedMeasurements"]}, {"run_mismatch", "scope_mismatch"})
        two = run(report(scope([bin_("a")], [hit("a", 1)]), scope([bin_("a")], [hit("a", 1, digest="D2")], digest="D2")))
        self.assertEqual(len(two["scopes"]), 2)

    def test_refusals_and_provenance(self):
        for header in (dict(snapshotId="S2"), dict(profileId="q"), dict(kind="formal"), dict(runId=None), dict(scopes=5)):
            with self.assertRaises(ValueError, msg=header):
                run(report(**header))
        for bad in (None, [], "coverage"):
            with self.assertRaises(ValueError):
                run(bad)
        for source in ("demo", " DEMO ", "synthetic", "not_run", "", None, 7):
            self.assertFalse(run(report(provenance=source))["countable"], repr(source))
        out = run(report())
        self.assertEqual((out["countable"], out["verified"]), (True, False))
        self.assertIn("merge_across_runs", out["unsupported"])

    def test_malformed_scopes_are_rejected_not_crashing(self):
        good = scope([bin_("a")], [hit("a", 1)])
        out = run(report(5, dict(good, bins=5), dict(good, measurements=[1]), dict(good, definitionDigest=""),
                         scope([bin_("a"), bin_("a")], []), good, good))
        self.assertEqual(len(out["scopes"]), 1)
        self.assertEqual(len(out["rejected"]), 6)
        self.assertEqual(out["rejected"][-1]["reason"], "duplicate scope")

    def test_input_is_not_modified(self):
        r = report(scope([bin_("a")], [hit("a", 1)]))
        before = deepcopy(r)
        run(r)
        self.assertEqual(r, before)


if __name__ == "__main__":
    unittest.main()
