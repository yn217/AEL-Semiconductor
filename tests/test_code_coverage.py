from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from code_coverage import check_compatible, compare_tools, import_run, merge, summarize

LEN = {"rtl/a.sv": 50}


def reg(key, kind="line", hit=1, spans=((1, 2),), inst="top"):
    return dict(metricKind=kind, toolRegionKey=key, instanceRef=inst, artifactRef="rtl/a.sv",
                sourceSpans=[list(s) for s in spans], hitCount=hit)


def run(rid, regions, **over):
    base = dict(runId=rid, toolId="vcs", toolVersion="1", compileDigest="c", instrumentationDigest="i",
                sourceDigest="s", regions=regions)
    base.update(over)
    return import_run(base, LEN)


class CodeCoverageTest(unittest.TestCase):
    def test_import_validation(self):
        with self.assertRaises(ValueError):
            import_run(dict(runId="r"), LEN)
        with self.assertRaises(ValueError):
            run("r", [reg("a", kind="bogus")])
        with self.assertRaises(ValueError):
            run("r", [reg("a", hit=-1)])
        with self.assertRaises(ValueError):
            run("r", [reg("a"), reg("a")])

    def test_unresolved_span_is_unknown_and_kept(self):
        r = run("r", [reg("a", spans=((1, 99),)), reg("b", spans=())])
        for k in r["regions"].values():
            self.assertEqual(k["status"], "unknown")
        self.assertEqual({k[2] for k in r["regions"]}, {"a", "b"})
        self.assertEqual(summarize(r["regions"])["line"]["unknown"], 2)

    def test_unmeasured_differs_from_zero_hit(self):
        s = summarize(run("r", [reg("a", hit=None), reg("b", hit=0), reg("c", hit=2)])["regions"] and
                      run("r", [reg("a", hit=None), reg("b", hit=0), reg("c", hit=2)])["regions"])["line"]
        self.assertEqual((s["unmeasured"], s["uncovered"], s["covered"]), (1, 1, 1))
        self.assertFalse(s["complete"])

    def test_metrics_never_averaged(self):
        r = run("r", [reg("a"), reg("b", kind="branch", hit=0)])
        s = summarize(r["regions"])
        self.assertEqual((s["line"]["percent"], s["branch"]["percent"]), (100.0, 0.0))
        self.assertNotIn("percent", {k for k in s if k not in ("line", "branch")})

    def test_different_compile_rejected(self):
        a, b = run("a", [reg("x")]), run("b", [reg("x")], compileDigest="other")
        self.assertIn("compileDigest differs", check_compatible(a, b))
        self.assertFalse(merge([a, b], "sum")["merged"])
        for field in ("sourceDigest", "instrumentationDigest"):
            c = run("c", [reg("x")], **{field: "z"})
            self.assertFalse(merge([a, c], "sum")["merged"])

    def test_universe_mismatch_rejected_unless_proven(self):
        a, b = run("a", [reg("x")]), run("b", [reg("x"), reg("y")])
        self.assertFalse(merge([a, b], "union")["merged"])
        proof = dict(adapterId="ad", compatibleRuns=["a", "b"])
        self.assertTrue(check_compatible(a, b, proof) == [])
        self.assertFalse(check_compatible(a, run("c", [reg("x")], compileDigest="q"), proof) == [])

    def test_proof_cannot_cross_tools(self):
        a, b = run("a", [reg("x")]), run("b", [reg("x")], toolId="xcelium")
        self.assertTrue(check_compatible(a, b, dict(adapterId="ad", compatibleRuns=["a", "b"])))

    def test_rule_must_be_given(self):
        a, b = run("a", [reg("x")]), run("b", [reg("x")])
        self.assertFalse(merge([a, b])["merged"])
        self.assertFalse(merge([a, b], "average")["merged"])

    def test_duplicate_run_counted_once(self):
        a = run("a", [reg("x", hit=3)])
        again = run("a", [reg("x", hit=3)])
        copy = run("b", [reg("x", hit=3)])
        m = merge([a, again], "sum")
        self.assertEqual(m["regions"][("line", "top", "x")]["hitCount"], 3)
        self.assertEqual(m["duplicates"], ["a"])
        same_content = merge([a, copy], "sum")
        self.assertEqual(same_content["regions"][("line", "top", "x")]["hitCount"], 3)

    def test_sum_and_union(self):
        a, b = run("a", [reg("x", hit=0), reg("y", hit=2)]), run("b", [reg("x", hit=4), reg("y", hit=3)])
        s = merge([a, b], "sum")["regions"]
        self.assertEqual((s[("line", "top", "x")]["hitCount"], s[("line", "top", "y")]["hitCount"]), (4, 5))
        u = merge([run("a", [reg("x", hit=0)]), run("b", [reg("x", hit=0)], runId="b2")], "union")
        self.assertEqual(summarize(u["regions"])["line"]["uncovered"], 1)
        u2 = merge([a, b], "union")
        self.assertEqual(summarize(u2["regions"])["line"]["covered"], 2)

    def test_merge_keeps_unknown_and_unmeasured(self):
        a = run("a", [reg("x", hit=None), reg("y", spans=((1, 99),))])
        b = run("b", [reg("x", hit=None), reg("y")])
        m = merge([a, b], "sum")["regions"]
        self.assertEqual(m[("line", "top", "x")]["status"], "unmeasured")
        self.assertEqual(m[("line", "top", "y")]["status"], "unknown")

    def test_cross_tool_separate_columns(self):
        a = run("a", [reg("x", hit=1)])
        b = run("b", [reg("x", hit=0)], toolId="xcelium")
        cols = compare_tools([a, b])
        self.assertEqual(set(cols), {"vcs", "xcelium"})
        self.assertEqual(cols["vcs"]["summary"]["line"]["percent"], 100.0)
        self.assertEqual(cols["xcelium"]["summary"]["line"]["percent"], 0.0)

    def test_same_tool_column_without_rule_not_merged(self):
        cols = compare_tools([run("a", [reg("x")]), run("b", [reg("x")])])
        self.assertFalse(cols["vcs"]["merged"])
        self.assertEqual(cols["vcs"]["summary"], {})


if __name__ == "__main__":
    unittest.main()
