from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from code_coverage import check_compatible, compare_tools, evaluate, import_run, merge, summarize

LEN = {"rtl/a.sv": 50}


def reg(key, kind="line", hit=1, spans=((1, 2),), inst="top"):
    return dict(metricKind=kind, toolRegionKey=key, instanceRef=inst, artifactRef="rtl/a.sv",
                sourceSpans=[list(s) for s in spans], hitCount=hit)


def run(rid, regions, **over):
    base = dict(runId=rid, toolId="vcs", toolVersion="1", compileDigest="c", instrumentationDigest="i",
                sourceDigest="s", snapshotId="s1", profileId="p1", regions=regions, metricDefinitions=[dict(metricKind="line", toolDefinition={})])
    base.update(over)
    return import_run(base, LEN)


class CodeCoverageTest(unittest.TestCase):
    def test_same_key_different_source_region_is_incompatible(self):
        a = run('a', [reg('x', spans=((1, 2),))])
        b = run('b', [reg('x', spans=((3, 4),))])
        self.assertFalse(merge([a, b], 'sum')['merged'])
        self.assertTrue(any('region definition' in reason for reason in check_compatible(a, b)))

    def test_single_demo_is_not_evidence(self):
        demo = run('demo', [reg('x')], provenance='demo')
        result = compare_tools([demo])
        self.assertFalse(any(column.get('summary') for column in result.values()))

    def test_malformed_span_is_unknown(self):
        imported = run('r', [dict(reg('x'), sourceSpans=[['bad', 2], [1]])])
        self.assertEqual(next(iter(imported['regions'].values()))['status'], 'unknown')

    def test_conflicting_run_identity(self):
        a = run('same', [reg('x', hit=1)])
        conflict = run('same', [reg('x', hit=2)])
        self.assertFalse(merge([a, conflict], 'sum')['merged'])

    def test_import_validation(self):
        with self.assertRaises(ValueError):
            import_run(dict(runId="r"), LEN)
        with self.assertRaises(ValueError):
            run("r", [reg("a", kind="bogus")])
        with self.assertRaises(ValueError):
            run("r", [reg("a", hit=-1)])
        with self.assertRaises(ValueError):
            run("r", [reg("a"), reg("a")])

    def test_undecided_status_stays_unknown_despite_hits(self):
        for status in ("unknown", "bogus"):
            imported = run("r", [dict(reg("a", hit=3), status=status)])
            region = next(iter(imported["regions"].values()))
            self.assertEqual(region["status"], "unknown")
            self.assertEqual(summarize(imported["regions"])["line"]["covered"], 0)
            self.assertEqual(summarize(imported["regions"])["line"]["unknown"], 1)

    def test_measured_without_hitcount_is_unknown_not_error(self):
        imported = run("r", [dict(reg("a", hit=None), status="measured")])
        region = next(iter(imported["regions"].values()))
        self.assertEqual(region["status"], "unknown")
        self.assertEqual(summarize(imported["regions"])["line"]["unknown"], 1)

    def test_undecided_status_in_merge_stays_unknown(self):
        a = run("a", [dict(reg("x", hit=3), status="bogus")])
        b = run("b", [reg("x", hit=0)])
        merged = merge([a, b], "union")
        self.assertTrue(merged["merged"])
        self.assertEqual(merged["regions"][("line", "top", "x")]["status"], "unknown")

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

    def test_proven_universe_mismatch_merges_without_keyerror(self):
        a = run("a", [reg("x", hit=1)])
        b = run("b", [reg("x", hit=2), reg("y", hit=5)])
        proof = dict(adapterId="ad", compatibleRuns=["a", "b"])
        for order in ([a, b], [b, a]):
            m = merge(order, "sum", proof)
            self.assertTrue(m["merged"])
            self.assertEqual(m["regions"][("line", "top", "x")]["hitCount"], 3)
            y = m["regions"][("line", "top", "y")]
            self.assertEqual((y["status"], y["hitCount"]), ("unknown", None))

    def test_proof_does_not_override_compile_source_instrumentation(self):
        a = run("a", [reg("x")])
        proof = dict(adapterId="ad", compatibleRuns=["a", "c"])
        for field in ("compileDigest", "sourceDigest", "instrumentationDigest"):
            c = run("c", [reg("x"), reg("y")], **{field: "z"})
            self.assertIn(field + " differs", check_compatible(a, c, proof))
            self.assertFalse(merge([a, c], "sum", proof)["merged"])
        c = run("c", [reg("x")], snapshotId="other")
        self.assertFalse(merge([a, c], "sum", proof)["merged"])

    def test_proof_without_adapter_or_listing_run_rejected(self):
        a, b = run("a", [reg("x")]), run("b", [reg("x"), reg("y")])
        self.assertFalse(merge([a, b], "union", dict(compatibleRuns=["a", "b"]))["merged"])
        self.assertFalse(merge([a, b], "union", dict(adapterId="ad", compatibleRuns=["a"]))["merged"])

    def test_tool_version_difference_and_proof(self):
        a, b = run("a", [reg("x")]), run("b", [reg("x")], toolVersion="2")
        self.assertIn("toolVersion differs", check_compatible(a, b))
        self.assertFalse(merge([a, b], "sum")["merged"])
        self.assertFalse(merge([a, b], "sum", dict(toolVersionsCompatible=False))["merged"])
        self.assertTrue(merge([a, b], "sum", dict(adapterId="ad", toolVersionsCompatible=True))["merged"])
        self.assertFalse(merge([a, b], "sum", dict(toolVersionsCompatible=True))["merged"])
        c = run("c", [reg("x")], toolVersion="2", compileDigest="q")
        self.assertFalse(merge([a, c], "sum", dict(toolVersionsCompatible=True))["merged"])

    def test_span_boundaries(self):
        cases = {"lo": (1, 1), "hi": (50, 50), "all": (1, 50), "zero": (0, 1), "over": (1, 51), "rev": (2, 1)}
        r = run("r", [reg(k, spans=(s,)) for k, s in cases.items()])
        st = {k[2]: v["status"] for k, v in r["regions"].items()}
        self.assertEqual({k: st[k] for k in ("lo", "hi", "all")}, dict(lo="measured", hi="measured", all="measured"))
        self.assertEqual({st[k] for k in ("zero", "over", "rev")}, {"unknown"})

    def test_mixed_none_and_numeric_hits(self):
        a, b = run("a", [reg("x", hit=None)]), run("b", [reg("x", hit=3)])
        key = ("line", "top", "x")
        self.assertIsNone(merge([a, b], "sum")["regions"][key]["hitCount"])
        self.assertEqual(merge([b, a], "sum")["regions"][key]["knownHitLowerBound"], 3)
        self.assertTrue(merge([a, b], "union")["regions"][key]["covered"])
        z = run("z", [reg("x", hit=0)])
        self.assertEqual(summarize(merge([a, z], "union")["regions"])["line"]["unmeasured"], 1)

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
        self.assertEqual(same_content["regions"][("line", "top", "x")]["hitCount"], 6)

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

    def test_tool_definition_kept_and_same_definition_merges(self):
        defs = [dict(metricKind="condition", toolDefinition={"mode": "A"})]
        a = run("a", [reg("x")], metricDefinitions=defs)
        self.assertEqual(a["metricDefinitions"], defs)
        same = run("b", [reg("x", hit=2)], metricDefinitions=[dict(defs[0])])
        self.assertTrue(merge([a, same], "sum")["merged"])

    def test_different_tool_definition_refused_in_either_order(self):
        a = run("a", [reg("x")], metricDefinitions=[dict(metricKind="condition", toolDefinition={"mode": "A"})])
        b = run("b", [reg("x")], metricDefinitions=[dict(metricKind="condition", toolDefinition={"mode": "B"})])
        for order in ([a, b], [b, a]):
            m = merge(order, "sum")
            self.assertFalse(m["merged"])
            self.assertIn("metricDefinitions differ", m["reasons"])

    def test_missing_definition_refused_not_treated_as_equal(self):
        defs = [dict(metricKind="condition", toolDefinition={"mode": "A"})]
        with_defs = run("a", [reg("x")], metricDefinitions=defs)
        without = run("b", [reg("x", hit=2)], metricDefinitions=None)
        for order in ([with_defs, without], [without, with_defs]):
            m = merge(order, "sum")
            self.assertFalse(m["merged"])
            self.assertIn("metricDefinitions missing", m["reasons"])
        both_missing = merge([run("a", [reg("x")], metricDefinitions=None),
                              run("b", [reg("x", hit=2)], metricDefinitions=None)], "sum")
        self.assertFalse(both_missing["merged"])
        self.assertIn("metricDefinitions missing", both_missing["reasons"])

def sreg(i, kind):
    return dict(id=i, metricKind=kind)


def meas(i, hits=None, status="measured", ex=None):
    return dict(regionRef=i, hitCount=hits, status=status, exclusionRef=ex)


class ShortfallTest(unittest.TestCase):
    def test_line_full_branch_short(self):
        r = evaluate([sreg("L", "line"), sreg("B1", "branch"), sreg("B2", "branch")],
                     [meas("L", 3), meas("B1", 1), meas("B2", 0)])
        self.assertEqual(r["metrics"]["line"]["status"], "complete")
        self.assertEqual(r["metrics"]["branch"]["status"], "shortfall")
        self.assertEqual(r["metrics"]["statement"]["status"], "not_evaluated")
        self.assertEqual(r["specObligationSatisfaction"], "unknown")

    def test_unmeasured_vs_hit0(self):
        r = evaluate([sreg("A", "toggle"), sreg("B", "toggle"), sreg("C", "toggle")],
                     [meas("A", 0), meas("C", None, "unmeasured")])
        c = r["metrics"]["toggle"]["counts"]
        self.assertEqual((c["hit0"], c["unmeasured"]), (1, 2))

    def test_unreachable_needs_evidence(self):
        regs = [sreg("F", "fsm")]
        m = [meas("F", 0, "unreachable", "E1")]
        self.assertEqual(evaluate(regs, m)["regions"][0]["state"], "unknown")
        self.assertEqual(evaluate(regs, m, [dict(id="E1")])["regions"][0]["state"], "unknown")
        e = [dict(id="E1", formalEvidenceRef="F-1")]
        self.assertEqual(evaluate(regs, m, e)["regions"][0]["state"], "unreachable_candidate")
        e = [dict(id="E1", humanRationale="why", approval="approved")]
        r = evaluate(regs, m, e)
        self.assertEqual(r["regions"][0]["state"], "excluded")
        self.assertIsNone(r["metrics"]["fsm"]["percent"])

    def test_exclusion_unapproved_and_hits(self):
        m = [meas("X", 0, "excluded", "E1")]
        self.assertEqual(evaluate([sreg("X", "line")], m, [dict(id="E1")])["regions"][0]["state"], "unknown")
        m = [meas("X", 2, "excluded", "E1")]
        e = [dict(id="E1", approval="approved")]
        self.assertEqual(evaluate([sreg("X", "line")], m, e)["regions"][0]["state"], "unknown")

    def test_no_average_and_percent_per_metric(self):
        r = evaluate([sreg("L", "line"), sreg("C", "condition")], [meas("L", 1), meas("C", 0)])
        self.assertEqual(r["metrics"]["line"]["percent"], 100.0)
        self.assertEqual(r["metrics"]["condition"]["percent"], 0.0)
        self.assertNotIn("percent", r)

    def test_unsupported_kind_conflict_invalid_duplicates(self):
        r = evaluate([sreg("U", "path"), sreg("D", "line"), sreg("D", "line"), sreg("K", "line"), sreg("N", "line")],
                     [meas("D", 1), meas("K", 1), meas("K", 0), meas("N", -1)])
        self.assertEqual(r["unsupportedRegions"], ["U"])
        self.assertEqual(r["metrics"]["line"]["total"], 3)
        states = {d["regionRef"]: d["state"] for d in r["regions"]}
        self.assertEqual((states["U"], states["K"], states["N"]), ("unknown",) * 3)

    def test_identical_duplicate_measurement_not_double_counted(self):
        r = evaluate([sreg("D", "line")], [meas("D", 1), meas("D", 1)])
        self.assertEqual(r["metrics"]["line"]["counts"]["covered"], 1)

    def test_tool_unknown_status_is_not_decided(self):
        r = evaluate([sreg("U", "line"), sreg("V", "line"), sreg("M", "line")],
                     [meas("U", 3, "unknown"), meas("V", None, "unknown"), meas("M", None, "measured")])
        self.assertEqual({d["regionRef"]: d["state"] for d in r["regions"]},
                         {"U": "unknown", "V": "unknown", "M": "unknown"})
        self.assertEqual(r["metrics"]["line"]["counts"]["covered"], 0)

    def test_unsupported_tool_attributes_make_region_unknown(self):
        r = evaluate([dict(sreg("R", "line"), toolAttributes={"x": 1}), sreg("S", "line")],
                     [meas("R", 2), dict(meas("S", 2), toolAttributes={"y": 1})])
        self.assertEqual([d["state"] for d in r["regions"]], ["unknown", "unknown"])
        self.assertEqual(r["metrics"]["line"]["counts"]["covered"], 0)


if __name__ == "__main__":
    unittest.main()
