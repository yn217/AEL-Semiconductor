from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import expression_split as es


class SplitTest(unittest.TestCase):
    def test_invalid_domains_and_duplicate_writers_are_not_resolved(self):
        with self.assertRaises(ValueError):
            es.enum_split(["A", {}])
        for axes, rules in (({"a": []}, {}), ({"a": [0]}, {"r": {"missing": {1}}})):
            result = es.cross_check(axes, rules)
            self.assertEqual((result["status"], result["exhaustive"], result["exclusive"]),
                             ("unknown", "unknown", "unknown"))
        updates = [dict(id="u", target="q", expr=lambda s: 1),
                   dict(id="u", target="q", expr=lambda s: 2)]
        with self.assertRaises(ValueError):
            es.apply_updates({"q": 0}, updates, {"q": "u"})

    def test_bool_unknown_separate(self):
        self.assertEqual([c["kind"] for c in es.bool_split()], ["false", "true", "unknown"])
        self.assertIsNone(es.bool_split()[2]["value"])

    def test_integer_boundaries(self):
        r = es.integer_split(5, 0, 10)
        self.assertEqual(r["points"], [4, 5, 6])
        self.assertEqual([x["kind"] for x in r["ranges"]], ["below", "at", "above"])
        edge = es.integer_split(0, 0, 10)
        self.assertEqual(edge["points"], [0, 1])
        self.assertEqual([x["kind"] for x in edge["ranges"]], ["at", "above"])
        out = es.integer_split(20, 0, 10)
        self.assertFalse(out["kContained"])
        self.assertEqual(out["points"], [])
        self.assertEqual((out["ranges"][0]["lower"], out["ranges"][0]["upper"]), (0, 10))
        with self.assertRaises(ValueError):
            es.integer_split(1, 5, 0)
        with self.assertRaises(ValueError):
            es.integer_split("1", 0, 2)

    def test_enum(self):
        self.assertEqual(len(es.enum_split(["A", "B", "C"])), 3)
        with self.assertRaises(ValueError):
            es.enum_split(["A", "A"])

    def test_exhaustive_and_exclusive_independent(self):
        axes = dict(x=["lo", "hi"], y=[0, 1])
        hole = es.cross_check(axes, dict(r1=dict(x={"lo"}), r2=dict(x={"hi"}, y={0})))
        self.assertFalse(hole["exhaustive"])
        self.assertTrue(hole["exclusive"])
        over = es.cross_check(axes, dict(r1=dict(x={"lo", "hi"}), r2=dict(y={0})))
        self.assertTrue(over["exhaustive"])
        self.assertFalse(over["exclusive"])
        ok = es.cross_check(axes, dict(r1=dict(x={"lo"}), r2=dict(x={"hi"})))
        self.assertTrue(ok["exhaustive"] and ok["exclusive"])

    def test_cross_limit_not_success(self):
        axes = {"a": list(range(1000)), "b": list(range(1000))}
        r = es.cross_check(axes, {})
        self.assertEqual((r["status"], r["exhaustive"], r["exclusive"]), ("limit", "unknown", "unknown"))

    def test_simultaneous_updates_use_pre(self):
        pre = dict(a=1, b=2)
        r = es.apply_updates(pre, [dict(id="u1", target="a", expr=lambda s: s["b"]),
                                   dict(id="u2", target="b", expr=lambda s: s["a"])])
        self.assertEqual(r["post"], dict(a=2, b=1))
        self.assertEqual(pre, dict(a=1, b=2))

    def test_conflicting_write_undefined(self):
        ups = [dict(id="u1", target="q", expr=lambda s: 1), dict(id="u2", target="q", expr=lambda s: 2)]
        r = es.apply_updates(dict(q=0), ups)
        self.assertEqual(r["post"]["q"], es.UNDEFINED)
        self.assertEqual(r["conflicts"][0]["writers"], ["u1", "u2"])
        self.assertEqual(es.apply_updates(dict(q=0), ups, dict(q="u2"))["post"]["q"], 2)
        same = [dict(id="u1", target="q", expr=lambda s: 1), dict(id="u2", target="q", expr=lambda s: 1)]
        self.assertEqual(es.apply_updates(dict(q=0), same)["post"]["q"], 1)

    def test_no_cross_domain_interpolation(self):
        s = {0: 5, 10: 7}
        self.assertEqual(es.sample_at(s, "clk_a", 0, "clk_a")["value"], 5)
        self.assertEqual(es.sample_at(s, "clk_a", 5, "clk_a")["status"], "unknown")
        self.assertEqual(es.sample_at(s, "clk_a", 0, "clk_b")["status"], "unknown")


def _ctx(**over):
    base = dict(snapshotId="s1", profileId="p1", scopeRef="scope", event="e", domainRef="clk",
                phase="sampled", cycleOffset=0, bindings=[], inputDigest="d", limits={})
    base.update(over)
    return base


class SplitEvaluationPathTest(unittest.TestCase):
    BOOL = {"kind": "bool"}

    def cell(self, result, **sel):
        return next(c for c in result["cells"] if c["selections"] == sel)

    def test_bool_cells_evaluated_with_unknown_separate(self):
        r = es.split_condition("a && b", dict(a=self.BOOL, b=self.BOOL))
        self.assertEqual(r["status"], "split")
        self.assertEqual(len(r["cells"]), 9)
        self.assertEqual(self.cell(r, a="true", b="true")["value"], dict(type="Bool", value=True))
        self.assertEqual(self.cell(r, a="false", b="unknown")["value"], dict(type="Bool", value=False))
        self.assertEqual(self.cell(r, a="true", b="unknown")["status"], "unknown")
        self.assertNotIn("value", self.cell(r, a="unknown", b="unknown"))

    def test_integer_points_evaluated_ranges_not(self):
        r = es.split_condition("n >= 5", dict(n=dict(kind="int", k=5, lower=0, upper=10)))
        values = {c["selections"]["n"]: c["value"]["value"] for c in r["cells"]}
        self.assertEqual(values, {"4": False, "5": True, "6": True})
        self.assertFalse(r["rangesEvaluated"])
        self.assertEqual([x["kind"] for x in r["ranges"]["n"]], ["below", "at", "above"])

    def test_enum_cells_unknown_not_guessed(self):
        r = es.split_condition("m == 1", dict(m=dict(kind="enum", values=["A", "B"])))
        self.assertEqual([c["status"] for c in r["cells"]], ["unknown", "unknown"])

    def test_boundary_must_match_expression(self):
        int_dom = dict(kind="int", k=100, lower=0, upper=200)
        for text in ("n >= 5", "n >= 5 && n < 8", "n + 1 > 0"):
            r = es.split_condition(text, dict(n=int_dom))
            self.assertEqual((r["status"], r["cells"]), ("unknown", []), text)
            self.assertEqual(r["diagnostics"][0]["code"], "BOUNDARY_MISMATCH")
        r = es.split_condition("5 <= n", dict(n=dict(kind="int", k=5, lower=0, upper=10)))
        self.assertEqual(r["status"], "split")

    def test_sample_without_domain_is_unknown(self):
        self.assertEqual(es.sample_at({0: 1}, None, 0, None)["status"], "unknown")
        self.assertEqual(es.sample_at({0: 1}, "clk", 0, None)["status"], "unknown")

    def test_missing_domain_is_unknown(self):
        r = es.split_condition("a && b", dict(a=self.BOOL))
        self.assertEqual((r["status"], r["cells"]), ("unknown", []))
        self.assertEqual(r["diagnostics"][0]["code"], "NO_DOMAIN")

    def test_bad_domain_and_syntax(self):
        self.assertEqual(es.split_condition("n > 1", dict(n=dict(kind="int", k=1, lower=5, upper=0)))["status"], "error")
        self.assertEqual(es.split_condition("n > 1", dict(n=dict(kind="real")))["status"], "unknown")
        self.assertEqual(es.split_condition("a ? b : c", dict())["status"], "unsupported")

    def test_cell_limit(self):
        names = ["v%d" % i for i in range(11)]
        r = es.split_condition(" && ".join(names), {n: self.BOOL for n in names})
        self.assertEqual((r["status"], r["cells"]), ("limit", []))

    def test_language_version_differs(self):
        r = es.split_condition("a", dict(a=self.BOOL), language="sael-expr-v2")
        self.assertEqual((r["status"], r["cells"]), ("unsupported", []))
        self.assertEqual(es.split_condition("a", dict(a=self.BOOL), language="sael-expr-v1")["status"], "split")

    def test_snapshot_and_profile_mismatch(self):
        same = es.split_condition("a", dict(a=self.BOOL), expected_context=_ctx(), actual_context=_ctx())
        self.assertEqual(same["status"], "split")
        for key in ("snapshotId", "profileId"):
            r = es.split_condition("a", dict(a=self.BOOL), expected_context=_ctx(), actual_context=_ctx(**{key: "other"}))
            self.assertEqual((r["status"], r["cells"]), ("error", []))
        r = es.split_condition("a", dict(a=self.BOOL), expected_context=_ctx())
        self.assertEqual(r["status"], "unknown")

    def test_apply_updates_with_unknown(self):
        pre = dict(q=0)
        ups = [dict(id="u1", target="q", expr=lambda s: 1), dict(id="u2", target="q", expr=lambda s: None)]
        r = es.apply_updates(pre, ups)
        self.assertEqual(r["post"]["q"], es.UNKNOWN)
        self.assertEqual(r["conflicts"], [])
        self.assertEqual(r["unknowns"][0]["writers"], ["u1", "u2"])
        self.assertEqual(es.apply_updates(pre, ups, dict(q="u1"))["post"]["q"], 1)
        self.assertEqual(es.apply_updates(pre, ups, dict(q="u2"))["post"]["q"], es.UNKNOWN)
        single = [dict(id="u1", target="q", expr=lambda s: dict(status="unknown"))]
        self.assertEqual(es.apply_updates(pre, single)["post"]["q"], es.UNKNOWN)


class SplitRegistrationTest(unittest.TestCase):
    def setUp(self):
        self.split = es.split_condition("a && b", dict(a=dict(kind="bool"), b=dict(kind="bool")))

    def test_decision_table_candidates(self):
        import decision_table
        rows = decision_table.split_candidate_rows("T1", "p1", self.split)
        self.assertEqual(len(rows), 9)
        self.assertEqual(len({r["id"] for r in rows}), 9)
        self.assertTrue(all(not r["verified"] for r in rows))
        states = {r["specificationState"] for r in rows}
        self.assertEqual(states, {"needs_review", "unknown"})
        self.assertEqual(decision_table.split_candidate_rows("T1", "p1", dict(status="unknown", cells=[])), [])

    def test_interaction_pairs_no_cross_domain_inference(self):
        import interaction_cases
        pairs = interaction_cases.split_ref_pairs(self.split, dict(a="clk_a", b="clk_b"))["pairs"]
        self.assertEqual(pairs[0]["timing"], "cross_domain_unexpanded")
        self.assertEqual(interaction_cases.split_ref_pairs(self.split, dict(a="c", b="c"))["pairs"][0]["timing"], "same_domain")
        self.assertEqual(interaction_cases.split_ref_pairs(self.split, dict(a="c"))["pairs"][0]["timing"], "domain_unknown")

    def test_obligation_mapping_explicit_only(self):
        import decision_table
        import coverage_report
        rows = decision_table.split_candidate_rows("T1", "p1", self.split)
        r = coverage_report.map_split_to_obligations(rows, {rows[0]["id"]: ["OB1"], rows[1]["id"]: ["NOPE"]}, {"OB1"})
        self.assertEqual(r["counts"], dict(total=9, mapped=1, unmapped=8, evaluated=0, passed=0))
        self.assertEqual(r["rows"][0]["obligationState"], "mapped")
        self.assertEqual(r["rows"][1]["obligationState"], "unknown_obligation")
        self.assertEqual(r["rows"][2]["obligationState"], "unmapped")
        self.assertFalse(any(x["passed"] or x["evaluated"] for x in r["rows"]))


class NegativeBoundaryAndConflictTest(unittest.TestCase):
    BOOL = {"kind": "bool"}

    def test_negative_boundary_is_extracted(self):
        r = es.split_condition("n >= -1", dict(n=dict(kind="int", k=-1, lower=-5, upper=5)))
        self.assertEqual(r["status"], "split")
        values = {c["selections"]["n"]: c["value"]["value"] for c in r["cells"]}
        self.assertEqual(values, {"-2": False, "-1": True, "0": True})
        self.assertEqual([x["kind"] for x in r["ranges"]["n"]], ["below", "at", "above"])

    def test_negative_boundary_mismatch_is_unknown(self):
        r = es.split_condition("n >= -1", dict(n=dict(kind="int", k=5, lower=-5, upper=5)))
        self.assertEqual((r["status"], r["cells"]), ("unknown", []))
        self.assertEqual(r["diagnostics"][0]["code"], "BOUNDARY_MISMATCH")

    def test_known_conflict_reported_despite_unknown_writer(self):
        ups = [dict(id="u1", target="q", expr=lambda s: 1), dict(id="u2", target="q", expr=lambda s: 2),
               dict(id="u3", target="q", expr=lambda s: None)]
        r = es.apply_updates(dict(q=0), ups)
        self.assertEqual(r["post"]["q"], es.UNDEFINED)
        self.assertEqual(r["conflicts"][0]["writers"], ["u1", "u2", "u3"])
        self.assertEqual(r["unknowns"], [])

    def test_unknown_writer_with_single_known_value_stays_unknown(self):
        ups = [dict(id="u1", target="q", expr=lambda s: 1), dict(id="u2", target="q", expr=lambda s: None)]
        r = es.apply_updates(dict(q=0), ups)
        self.assertEqual((r["post"]["q"], r["conflicts"]), (es.UNKNOWN, []))

    def test_result_carries_phase_domain_and_digest(self):
        r = es.split_condition("a", dict(a=self.BOOL), phase="sample", domain="clk")
        self.assertEqual((r["phase"], r["domain"]), ("sample", "clk"))
        self.assertEqual(r["partitionId"], r["inputDigest"])
        self.assertEqual(r["provenance"]["text"], "a")
        again = es.split_condition("a", dict(a=self.BOOL), phase="sample", domain="clk")
        self.assertEqual(again["inputDigest"], r["inputDigest"])
        self.assertFalse(es.is_stale(r, again["inputDigest"]))

    def test_version_change_makes_split_stale(self):
        def split(ctx=_ctx(), **kwargs):
            options = dict(phase="sample", domain="clk")
            options.update(kwargs)
            return es.split_condition("a", dict(a=self.BOOL), expected_context=ctx, actual_context=ctx, **options)

        base = split()
        self.assertEqual(base["status"], "split")
        for changed in (split(phase="post"), split(domain="clk_b"), split(ctx=_ctx(snapshotId="s2"))):
            self.assertTrue(es.is_stale(base, changed["inputDigest"]))
        self.assertFalse(es.is_stale(base, split()["inputDigest"]))
        self.assertTrue(es.is_stale(base, es.split_condition("a && a", dict(a=self.BOOL))["inputDigest"]))

    def test_apply_updates_echoes_phase_and_domain(self):
        r = es.apply_updates(dict(q=0), [dict(id="u1", target="q", expr=lambda s: 1)],
                             phase="post", domain="clk")
        self.assertEqual((r["phase"], r["domain"]), ("post", "clk"))


class MultiBoundaryEnumProfileTest(unittest.TestCase):
    BOOL = {"kind": "bool"}

    def test_multiple_boundaries_partition_domain(self):
        r = es.split_condition("n >= 5 && n < 8", dict(n=dict(kind="int", k=5, lower=0, upper=10)))
        self.assertEqual(r["status"], "split")
        values = sorted(int(c["selections"]["n"]) for c in r["cells"])
        self.assertEqual(values, [4, 5, 6, 7, 8, 9])
        self.assertEqual([x["kind"] for x in r["ranges"]["n"]], ["below", "at", "between", "at", "above"])
        self.assertEqual(r["ranges"]["n"][2]["lower"], 6)
        self.assertEqual(r["ranges"]["n"][2]["upper"], 7)

    def test_boundary_not_declared_or_non_constant_is_unknown(self):
        for text, k in (("n == n", 5), ("n >= 5", 100)):
            r = es.split_condition(text, dict(n=dict(kind="int", k=k, lower=0, upper=10)))
            self.assertEqual((r["status"], r["cells"]), ("unknown", []), text)
            self.assertEqual(r["diagnostics"][0]["code"], "BOUNDARY_MISMATCH")

    def test_enum_values_bound_when_type_named(self):
        dom = dict(kind="enum", values=["A", "B"], enum="State")
        r = es.split_condition("m == n", dict(m=dom, n=dom))
        self.assertEqual(r["status"], "split")
        self.assertEqual(len(r["cells"]), 4)
        same = next(c for c in r["cells"] if c["selections"] == dict(m="A", n="A"))
        diff = next(c for c in r["cells"] if c["selections"] == dict(m="A", n="B"))
        self.assertEqual(same["value"], dict(type="Bool", value=True))
        self.assertEqual(diff["value"], dict(type="Bool", value=False))

    def test_enum_without_type_name_stays_unknown(self):
        dom = dict(kind="enum", values=["A", "B"])
        r = es.split_condition("m == n", dict(m=dom, n=dom))
        self.assertEqual({c["status"] for c in r["cells"]}, {"unknown"})

    def test_sample_with_unknown_value_is_unknown(self):
        self.assertEqual(es.sample_at({0: None}, "c", 0, "c")["status"], "unknown")
        self.assertEqual(es.sample_at({0: {"status": "unknown"}}, "c", 0, "c")["status"], "unknown")
        self.assertEqual(es.sample_at({0: 3}, "c", 0, "c"), dict(status="known", value=3))

    def test_candidate_rows_keep_version_and_reject_other_profile(self):
        import decision_table
        ctx = _ctx()
        s = es.split_condition("a", dict(a=self.BOOL), expected_context=ctx, actual_context=ctx,
                               phase="sample", domain="clk")
        rows = decision_table.split_candidate_rows("T1", "p1", s)
        self.assertTrue(all(r["inputDigest"] == s["inputDigest"] for r in rows))
        self.assertTrue(all(r["ruleVersion"] == es.RULE_VERSION for r in rows))
        self.assertTrue(all(r["profileId"] == "p1" and r["snapshotId"] == "s1" for r in rows))
        self.assertEqual(rows[0]["provenance"]["text"], "a")
        with self.assertRaises(ValueError):
            decision_table.split_candidate_rows("T1", "other", s)


if __name__ == "__main__":
    unittest.main()
