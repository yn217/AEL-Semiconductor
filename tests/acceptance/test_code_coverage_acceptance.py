"""docs/58 acceptance (V58-AT-01..05, CCOV-D01..06). Expected values are hand-derived from the fixture below."""
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import code_coverage as cc

LEN = {"rtl/fifo.sv": 40}


def reg(key, kind, hit, spans=((1, 2),), inst="top"):
    return dict(metricKind=kind, toolRegionKey=key, instanceRef=inst, artifactRef="rtl/fifo.sv",
                sourceSpans=[list(s) for s in spans], hitCount=hit)


def make(rid, regions, **over):
    base = dict(runId=rid, toolId="vcs", toolVersion="1", compileDigest="c1", instrumentationDigest="i1",
                sourceDigest="s1", snapshotId="s1", profileId="p1", regions=regions,
                metricDefinitions=[dict(metricKind=k, toolDefinition={}) for k in cc.METRICS])
    base.update(over)
    return cc.import_run(base, LEN)


# Fixture: 3 lines all hit; 2 branches (true hit, false 0); 1 toggle unmeasured.
FIXTURE = [reg("L1", "line", 5), reg("L2", "line", 2, ((3, 4),)), reg("L3", "line", 1, ((5, 5),)),
           reg("B1.true", "branch", 4), reg("B1.false", "branch", 0), reg("T1", "toggle", None)]


class Acceptance(unittest.TestCase):
    def test_ccov_d01_line_full_branch_gap_kept(self):
        s = cc.summarize(make("r", FIXTURE)["regions"])
        self.assertEqual((s["line"]["covered"], s["line"]["uncovered"], s["line"]["percent"]), (3, 0, 100.0))
        self.assertEqual((s["branch"]["covered"], s["branch"]["uncovered"], s["branch"]["percent"]), (1, 1, 50.0))
        ok = cc.summarize(make("r", [reg("L1", "line", 1), reg("B", "branch", 1)])["regions"])
        self.assertEqual(ok["branch"]["uncovered"], 0)

    def test_ccov_d02_compile_digest_merge(self):
        a, same = make("a", FIXTURE), make("b", FIXTURE, compileDigest="c1")
        self.assertTrue(cc.merge([a, same], "sum")["merged"])
        other = make("c", FIXTURE, compileDigest="c2")
        m = cc.merge([a, other], "sum")
        self.assertFalse(m["merged"])
        self.assertIn("compileDigest differs", m["reasons"])
        self.assertEqual(m["regions"], {})

    def test_ccov_d03_unmeasured_vs_zero_hit(self):
        regs = make("r", FIXTURE)["regions"]
        s = cc.summarize(regs)
        self.assertEqual((s["toggle"]["unmeasured"], s["toggle"]["uncovered"]), (1, 0))
        self.assertFalse(s["toggle"]["complete"])
        self.assertIsNone(s["toggle"]["percent"])
        self.assertEqual((s["branch"]["unmeasured"], s["branch"]["uncovered"]), (0, 1))
        self.assertIsNone(regs[("toggle", "top", "T1")]["hitCount"])
        self.assertEqual(regs[("branch", "top", "B1.false")]["hitCount"], 0)

    def test_ccov_d04_same_run_not_double_counted(self):
        a = make("a", [reg("L1", "line", 3)])
        m = cc.merge([a, make("a", [reg("L1", "line", 3)])], "sum")
        self.assertEqual(m["regions"][("line", "top", "L1")]["hitCount"], 3)
        self.assertEqual(len(m["runIds"]), 1)
        self.assertEqual(cc.merge([a, make("a2", [reg("L1", "line", 3)])], "sum")["regions"][("line", "top", "L1")]["hitCount"], 6)
        both = cc.merge([a, make("b", [reg("L1", "line", 4)])], "sum")
        self.assertEqual(both["regions"][("line", "top", "L1")]["hitCount"], 7)

    def test_ccov_d05_unknown_range_no_fabricated_highlight(self):
        regs = make("r", [reg("L1", "line", 5), reg("L9", "line", 5, ((30, 99),)),
                          reg("L8", "line", 1, ())])["regions"]
        self.assertTrue(regs[("line", "top", "L1")]["spanResolved"])
        for k in ("L9", "L8"):
            self.assertEqual(regs[("line", "top", k)]["status"], "unknown")
            self.assertFalse(regs[("line", "top", k)]["spanResolved"])
        s = cc.summarize(regs)["line"]
        self.assertEqual((s["covered"], s["unknown"]), (1, 2))
        self.assertFalse(s["complete"])

    def test_ccov_d06_no_cross_metric_average(self):
        s = cc.summarize(make("r", FIXTURE)["regions"])
        self.assertEqual(set(s), {"line", "branch", "toggle"})
        self.assertNotIn(75.0, [v["percent"] for v in s.values()])

    def test_v58_at01_fixture_independent_oracle(self):
        expected = {"line": (3, 0, 0, 0), "branch": (1, 1, 0, 0), "toggle": (0, 0, 1, 0)}
        s = cc.summarize(make("r", FIXTURE)["regions"])
        got = {k: (v["covered"], v["uncovered"], v["unmeasured"], v["unknown"]) for k, v in s.items()}
        self.assertEqual(got, expected)

    def test_v58_at02_missing_mismatch_unknown_distinct(self):
        r = make("r", [reg("A", "line", None), reg("B", "line", 0), reg("C", "line", 1, ((30, 99),))])
        s = cc.summarize(r["regions"])["line"]
        self.assertEqual((s["unmeasured"], s["uncovered"], s["unknown"], s["covered"]), (1, 1, 1, 0))
        a, b = make("a", [reg("A", "line", 1)]), make("b", [reg("A", "line", 1), reg("Z", "line", 1)])
        self.assertIn("metric universe differs", cc.check_compatible(a, b))
        with self.assertRaises(ValueError):
            cc.import_run(dict(runId="r"), LEN)

    def test_v58_at03_bidirectional_navigation(self):
        r = make("r", FIXTURE)
        row = r["regions"][("line", "top", "L2")]
        self.assertEqual((row["artifactRef"], row["sourceSpans"]), ("rtl/fifo.sv", [[3, 4]]))
        self.assertEqual(r["runId"], "r")
        finder = getattr(cc, "regions_for_source_line", None)
        self.assertIsNotNone(finder, "reverse lookup source line -> regions/run is not implemented")
        self.assertEqual([h["toolRegionKey"] for h in finder(r, "rtl/fifo.sv", 4)], ["L2"])

    def test_tool_version_difference_not_merged_without_proof(self):
        a, b = make("a", FIXTURE), make("b", FIXTURE, toolVersion="2")
        m = cc.merge([a, b], "sum")
        self.assertFalse(m["merged"])
        self.assertIn("toolVersion differs", m["reasons"])
        ok = cc.merge([a, b], "sum", {"adapterId": "ad", "toolVersionsCompatible": True})
        self.assertTrue(ok["merged"])

    def test_reverse_lookup_boundaries(self):
        r = make("r", FIXTURE + [reg("L9", "line", 1, ((30, 99),))])
        self.assertEqual(cc.regions_for_source_line(r, "rtl/fifo.sv", 3)[0]["toolRegionKey"], "L2")
        self.assertEqual(cc.regions_for_source_line(r, "rtl/fifo.sv", 5)[0]["runId"], "r")
        self.assertEqual(cc.regions_for_source_line(r, "rtl/fifo.sv", 40), [])
        self.assertEqual(cc.regions_for_source_line(r, "rtl/other.sv", 1), [])

    def test_snapshot_profile_unspecified_vs_specified_not_mixed(self):
        a, b = make("a", FIXTURE), make("b", FIXTURE, snapshotId=None)
        self.assertIn("snapshotId missing", cc.merge([a, b], "sum")["reasons"])

    def test_only_demo_runs_yield_no_merge(self):
        m = cc.merge([make("d", FIXTURE, provenance="demo")], "sum")
        self.assertFalse(m["merged"])
        self.assertEqual(m["runIds"], [])

    def test_v58_at04_different_snapshot_profile_not_mixed(self):
        a = make("a", FIXTURE, snapshotId="snap1", profileId="p1")
        b = make("b", FIXTURE, snapshotId="snap2", profileId="p1")
        c = make("c", FIXTURE, snapshotId="snap1", profileId="p2")
        self.assertFalse(cc.merge([a, b], "sum")["merged"], "different snapshot must not merge")
        self.assertFalse(cc.merge([a, c], "sum")["merged"], "different profile must not merge")
        self.assertTrue(cc.merge([a, make("a2", FIXTURE, snapshotId="snap1", profileId="p1")], "sum")["merged"])

    def test_v58_at05_not_run_and_demo_excluded(self):
        real = make("real", FIXTURE)
        other = [reg("L1", "line", 9), reg("L2", "line", 9, ((3, 4),)), reg("L3", "line", 9, ((5, 5),)),
                 reg("B1.true", "branch", 9), reg("B1.false", "branch", 9), reg("T1", "toggle", 9)]
        for bad in (make("demo", other, provenance="demo"), make("nr", other, status="not_run")):
            m = cc.merge([real, bad], "sum")
            self.assertNotIn(bad["runId"], m["runIds"], "demo/not_run run counted as achieved evidence")

    def test_contract_case_ids_present(self):
        d = json.loads((ROOT / "tests/contracts/verification-domain-detail-cases.json").read_text(encoding="utf-8"))
        ids = {c["id"] for c in d["cases"] if c["id"].startswith("CCOV-D")}
        self.assertEqual(ids, {f"CCOV-D0{i}" for i in range(1, 7)})


if __name__ == "__main__":
    unittest.main()
