from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from functional_coverage import CoverageError, CoverageView

D = "d" * 64


def view(hits, kinds=None, run_id=None, extra=()):
    kinds = kinds or ["normal"] * 6
    defs = [dict(id="CG", digest=D, coverpointRefs=["CP"], crossRefs=["X"], sampleEvent="@(posedge clk)",
                 iffRef="rst_n", instances=["u0"])]
    bins = [dict(id="B%d" % i, parentRef="X", kind=k, rangeSpec="r%d" % i, atLeast=2 if i == 5 else 1,
                 coord=[i // 3, i % 3], sourceAnchors=["A-1"] if i else []) for i, k in enumerate(kinds)]
    meas = [dict(runId="R1", definitionDigest=D, instanceRef="u0", binRef="B%d" % i,
                 hitCount=h, status="measured" if h is not None else "not_collected")
            for i, h in enumerate(hits)]
    return CoverageView(defs, bins, meas + list(extra), snapshot_id="s" * 64, profile="p", run_id=run_id)


class T(unittest.TestCase):
    def test_d01_d02_ignore_excluded_no_rate_with_unmeasured(self):
        d = view([3, 1, 1, 1, 0, None], ["ignore"] + ["normal"] * 5).denominator("CG", "u0")
        self.assertEqual((d["denominator"], d["knownCovered"], d["unmeasured"], d["zero"]), (5, 3, 1, 1))
        self.assertIsNone(d["percent"])
        self.assertEqual(d["excluded"][0]["binId"], "B0")

    def test_rate_when_fully_measured(self):
        self.assertEqual(view([1, 1, 0, 1, 1, 2]).denominator("CG", "u0")["percent"], 83.33)

    def test_d03_at_least(self):
        self.assertEqual(view([1] * 6).cell_detail("B5", "u0")["state"], "below_goal")

    def test_d04_illegal_not_covered(self):
        d = view([1, 1, 1, 1, 1, 2], ["illegal"] + ["normal"] * 5).denominator("CG", "u0")
        self.assertEqual((d["denominator"], d["knownCovered"], d["illegalHits"]), (5, 5, ["B0"]))

    def test_d06_digest_mismatch_rejected(self):
        bad = dict(runId="R1", definitionDigest="e" * 64, instanceRef="u1", binRef="B1", hitCount=9, status="measured")
        v = view([1, 1, 1, 1, 1, 2], extra=[bad])
        self.assertEqual(v.rejected, [dict(binRef="B1", reason="definition_digest_mismatch")])
        self.assertEqual(v.cell_detail("B1", "u1")["state"], "not_collected")

    def test_runs_not_merged(self):
        other = dict(runId="R2", definitionDigest=D, instanceRef="u0", binRef="B0", hitCount=1, status="measured")
        with self.assertRaises(CoverageError):
            view([1] * 6, extra=[other])
        v = view([1] * 6, extra=[other], run_id="R2")
        self.assertEqual(v.denominator("CG", "u0")["knownCovered"], 1)
        with self.assertRaises(CoverageError):
            view([1] * 6, run_id="NOPE")

    def test_unsupported_and_unknown_status(self):
        base = view([])
        m = [dict(runId="R1", definitionDigest=D, instanceRef="u0", binRef="B0", hitCount=None, status="unsupported"),
             dict(runId="R1", definitionDigest=D, instanceRef="u0", binRef="B1", hitCount=None, status="measured")]
        v = CoverageView(base.defs.values(), base.bins.values(), m, snapshot_id="s", profile="p")
        self.assertEqual((v.cell_detail("B0", "u0")["state"], v.cell_detail("B1", "u0")["state"]),
                         ("unsupported", "unknown"))

    def test_matrix_window_and_bounds(self):
        v = view([1] * 6)
        m = v.cross_matrix("X", "u0", 1, 1, 0, 2)
        self.assertEqual([(c["row"], c["col"]) for c in m["cells"]], [(1, 0), (1, 1)])
        self.assertEqual(m["totalCells"], 6)
        for kw in (dict(row_size=0), dict(col_size=10**6), dict(row_start=-1)):
            with self.assertRaises(CoverageError):
                v.cross_matrix("X", "u0", **kw)
        with self.assertRaises(CoverageError):
            v.cross_matrix("NOPE", "u0")
        with self.assertRaises(CoverageError):
            v.cross_matrix("CP", "u0")

    def test_other_profile_not_displayed(self):
        other = dict(runId="R1", definitionDigest=D, instanceRef="u1", binRef="B0",
                     hitCount=3, status="measured", profileId="other")
        v = view([1] * 6, extra=[other])
        self.assertEqual(v.rejected, [dict(binRef="B0", reason="profile_mismatch")])
        self.assertEqual(v.cell_detail("B0", "u1")["state"], "not_collected")

    def test_cell_detail_and_missing_source(self):
        v = view([1] * 6)
        d = v.cell_detail("B0", "u0")
        self.assertEqual((d["sampleEvent"], d["iffRef"], d["rangeSpec"], d["runId"]),
                         ("@(posedge clk)", "rst_n", "r0", "R1"))
        self.assertTrue(d["sourceMissing"])
        self.assertFalse(v.cell_detail("B1", "u0")["sourceMissing"])
        with self.assertRaises(CoverageError):
            v.cell_detail("NOPE", "u0")

    def test_table_and_unknown_parent(self):
        v = view([1] * 6)
        self.assertEqual(v.bin_table("CG", "u0")["total"], 6)
        self.assertEqual(v.covergroups()[0]["instances"], ["u0"])
        with self.assertRaises(CoverageError):
            CoverageView([], [dict(id="B", parentRef="Z", kind="normal")], [], snapshot_id="s", profile="p")


if __name__ == "__main__":
    unittest.main()
