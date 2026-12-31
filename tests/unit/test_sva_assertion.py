from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import sva_adapter as sva
import sva_assertion as timing

SRC = b"""module m(input logic clk, rst, a, b, c);
  a_same: assert property (@(posedge clk) disable iff (rst) a |-> b);
  a_next: assert property (@(posedge clk) a |=> b);
  a_seq: assert property (@(posedge clk) (a ##2 b) |-> c);
  a_seq_next: assume property (@(posedge clk) (a ##1 b) |=> c);
  a_samp: assert property (@(posedge clk) $rose(a) |=> $stable(b));
  a_noclk: assert property (a |-> b);
  a_ovl: assert property (@(posedge clk) a #-# b);
  a_plain: cover property (@(posedge clk) a);
endmodule
bind m chk u_chk(.clk(clk));
"""


def rows():
    return {r["name"] or r["kind"]: r for r in sva.inspect_bytes(SRC)["items"]}


def run(name):
    return timing.interpret(rows()[name])


class SvaTimingTests(unittest.TestCase):
    def test_truncated_clock_or_disable_cannot_determine_timing(self):
        import copy
        for field in ('clock', 'disable', 'antecedent'):
            row = copy.deepcopy(rows()['a_same'])
            row['components'][field]['truncated'] = True
            self.assertEqual(timing.interpret(row)['status'], 'unknown')

    def test_overlap_vs_nonoverlap(self):
        same, nxt = run("a_same")["relation"], run("a_next")["relation"]
        self.assertEqual((same["consequentEdgeOffset"], same["consequentEdge"]), (0, "same_edge_as_base"))
        self.assertEqual((nxt["consequentEdgeOffset"], nxt["consequentEdge"]), (1, "next_edge_after_base"))
        self.assertEqual(same["antecedentShape"], "single_cycle_syntax")
        self.assertEqual(same["base"], "antecedent_sample_edge")

    def test_sequence_antecedent_uses_end(self):
        for name, offset in (("a_seq", 0), ("a_seq_next", 1)):
            rel = run(name)["relation"]
            self.assertEqual(rel["antecedentShape"], "sequence")
            self.assertEqual(rel["base"], "antecedent_sequence_end")
            self.assertEqual(rel["consequentEdgeOffset"], offset)

    def test_separate_spans(self):
        spans = run("a_same")["spans"]
        for key in ("clocking", "disableIff", "antecedent", "consequent"):
            self.assertIsNotNone(spans[key], key)
        texts = [spans[k]["span"] for k in ("clocking", "disableIff", "antecedent", "consequent")]
        self.assertEqual(len({tuple(s.items()) for s in map(lambda s: s, texts)}), 4)
        samp = run("a_samp")["spans"]["sampledValueFunctions"]
        self.assertEqual([s["text"] for s in samp], ["$rose(a)", "$stable(b)"])

    def test_bind_is_separate(self):
        result = timing.interpret(rows()["bind"])
        self.assertEqual(result["status"], "structural")
        self.assertIsNone(result["relation"])
        self.assertEqual(result["spans"]["bindTarget"]["text"], "m")

    def test_sampling_and_reset_not_conflated(self):
        result = run("a_same")
        self.assertFalse(result["sampling"]["postNbaExpectationCheckedBySameEdgeSample"])
        self.assertFalse(result["disable"]["equivalentToSynchronousReset"])
        self.assertIsNone(run("a_next")["disable"])

    def test_unsupported_is_unknown(self):
        noclk = run("a_noclk")
        self.assertEqual(noclk["status"], "unknown")
        self.assertIsNone(noclk["relation"])
        self.assertEqual(timing.interpret(dict(kind="class", components={}))["status"], "unknown")
        self.assertEqual(timing.interpret(dict(kind="assert", components=dict(
            clock=dict(span={}, text="x"), implication="#-#")))["status"], "unknown")

    def test_no_implication_has_no_relation(self):
        result = run("a_plain")
        self.assertEqual(result["status"], "determined")
        self.assertIsNone(result["relation"])

    def test_truncated_temporal_list_is_unknown(self):
        row = dict(kind="assert", components=dict(
            clock=dict(span={}, text="x"), implication="|->", temporal=[dict(kind="X")] * 16))
        self.assertEqual(timing.interpret(row)["status"], "unknown")

    def test_missing_side_is_unknown(self):
        row = dict(kind="assert", components=dict(clock=dict(span={}, text="x"), implication="|=>"))
        self.assertEqual(timing.interpret(row)["status"], "unknown")


NAMED_SRC = b"""module m(input logic clk, a, b);
  sequence s1; a ##1 b; endsequence
  a_named: assert property (@(posedge clk) s1 |-> b);
  a_named_next: assert property (@(posedge clk) s1 |=> b);
  a_simple: assert property (@(posedge clk) a |-> b);
endmodule
"""


def _span(line=1, col=1, end_col=2):
    return dict(startLine=line, startColumn=col, endLine=line, endColumn=end_col)


def _row(ante_text="a", temporal=(), ante_extra=None, **comp):
    ante = dict(text=ante_text, span=_span())
    ante.update(ante_extra or {})
    c = dict(clock=dict(span=_span(), text="@(posedge clk)"), implication="|->", antecedent=ante,
             consequent=dict(text="b", span=_span(1, 10, 11)), temporal=list(temporal))
    c.update(comp)
    return dict(kind="assert", name="x", components=c)


class SvaTimingBoundaryTests(unittest.TestCase):
    def test_truncated_consequent_is_unknown(self):
        row = _row()
        row["components"]["consequent"]["truncated"] = True
        self.assertEqual(timing.interpret(row)["status"], "unknown")

    def named(self, name):
        rs = {r["name"]: r for r in sva.inspect_bytes(NAMED_SRC)["items"]}
        return timing.interpret(rs[name])

    def test_bare_identifier_reference_is_not_resolved(self):
        for name, offset in (("a_named", 0), ("a_named_next", 1)):
            result = self.named(name)
            self.assertIn("named sequence reference is not resolved", result.get("note", ""))
            self.assertEqual(result["relation"]["antecedentShape"], "single_cycle_syntax")
            self.assertEqual(result["relation"]["consequentEdgeOffset"], offset)

    def test_bare_identifier_note_only_for_identifier(self):
        self.assertNotIn("note", timing.interpret(_row("a & b")))
        # a plain signal is syntactically indistinguishable from a sequence name, so it is flagged too
        self.assertIn("note", self.named("a_simple"))
        self.assertIn("note", timing.interpret(_row("s1")))
        self.assertIn("note", timing.interpret(_row("_s$1")))
        self.assertNotIn("note", timing.interpret(_row("1s")))

    def test_truncated_antecedent_without_sequence_is_unknown(self):
        result = timing.interpret(_row("a ##", ante_extra=dict(truncated=True)))
        self.assertEqual(result["status"], "unknown")
        self.assertIsNone(result["relation"])

    def test_temporal_limit_boundary(self):
        filler = dict(kind="InvocationExpression", text="$rose(a)", span=_span(2, 1, 5))
        self.assertEqual(timing.interpret(_row(temporal=[filler] * 15))["status"], "determined")
        self.assertEqual(timing.interpret(_row(temporal=[filler] * 16))["status"], "unknown")

    def test_sequence_inside_antecedent_only(self):
        seq_in = dict(kind="DelayedSequenceExpr", text="a ##1 b", span=_span())
        seq_out = dict(kind="DelayedSequenceExpr", text="c ##1 d", span=_span(5, 1, 9))
        self.assertEqual(timing.interpret(_row(temporal=[seq_in]))["relation"]["antecedentShape"], "sequence")
        self.assertEqual(timing.interpret(_row(temporal=[seq_out]))["relation"]["antecedentShape"],
                         "single_cycle_syntax")

    def test_empty_clock_and_missing_parts_are_unknown(self):
        self.assertEqual(timing.interpret(_row(clock=None))["status"], "unknown")
        self.assertEqual(timing.interpret(_row(consequent=None))["status"], "unknown")
        self.assertEqual(timing.interpret(_row(antecedent=None))["status"], "unknown")

    def test_unknown_implication_operators_are_unknown(self):
        for op in ("#-#", "#=#", "->", ""):
            self.assertEqual(timing.interpret(_row(implication=op))["status"], "unknown", op)

    def test_version_and_profile_inputs_are_not_interpreted(self):
        # 9.2 has no version/profile rule, so interpret() must not invent one.
        base = timing.interpret(_row())
        other = _row()
        other.update(profileId="other-profile", version="v2", specVersion="9.9")
        self.assertEqual(timing.interpret(other), base)
        with self.assertRaises(TypeError):
            timing.interpret(_row(), profile="other-profile")
        self.assertNotIn("profile", base)
        self.assertNotIn("version", base)


import sva_assertion as sa


def inst(kind="assert", ref="i1"):
    return dict(kind=kind, instanceRef=ref, profileId="p")


def summ(ref="i1", **kw):
    base = dict(assertionInstanceRef=ref, attemptCount=5, nonvacuousPassCount=5, vacuousCount=0,
                failCount=0, disabledCount=0, pendingCount=0, snapshot="s1", profileId="p")
    base.update(kw)
    return base


class SvaAssertionTests(unittest.TestCase):
    def st(self, kind="assert", **kw):
        return sa.evaluate_assertion(inst(kind), summ(**kw))["status"]

    def test_distinct_statuses(self):
        self.assertEqual(self.st(), "nonvacuous_pass")
        self.assertEqual(self.st(attemptCount=0, nonvacuousPassCount=0), "attempt0")
        self.assertEqual(self.st(nonvacuousPassCount=0, vacuousCount=5), "vacuous_only")
        self.assertEqual(self.st(nonvacuousPassCount=0, disabledCount=5), "disabled")
        self.assertEqual(self.st(pendingCount=1), "pending")
        self.assertEqual(self.st(failCount=1), "failed")

    def test_no_summary_and_null_stats_not_pass(self):
        self.assertEqual(sa.evaluate_assertion(inst(), None)["status"], "not_run")
        r = sa.evaluate_assertion(inst(), summ(vacuousCount=None))
        self.assertEqual((r["status"], r["reason"]), ("unknown", "statistics_unknown"))
        self.assertFalse(r["autoPass"])

    def test_assume_and_cover_not_assert(self):
        self.assertEqual(self.st("assume"), "constraint_checked")
        self.assertEqual(self.st("assume", failCount=1), "constraint_violated")
        self.assertEqual(self.st("cover"), "covered")
        self.assertEqual(self.st("cover", nonvacuousPassCount=0, pendingCount=0), "not_covered")
        self.assertEqual(sa.evaluate_assertion(inst("bogus"), summ())["reason"], "unsupported_kind")

    def test_mismatch_and_invalid(self):
        r = sa.evaluate_assertion(inst(), summ(), snapshot="s2")
        self.assertEqual(r["reason"], "snapshot_or_profile_mismatch")
        self.assertEqual(sa.evaluate_assertion(inst(), summ(), profile="q")["status"], "unknown")
        self.assertEqual(sa.evaluate_assertion(inst(), summ(ref="other"))["reason"], "instance_mismatch")
        self.assertEqual(sa.evaluate_assertion(inst(), summ(failCount=-1))["reason"], "invalid_count")

    def cp(self, **kw):
        c = dict(id="c", needs=dict(antecedent="a", observation="o", completion="d"))
        c.update(kw)
        return c

    def test_checkpoint(self):
        ok = sa.evaluate_assertion(inst(), summ())
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [ok])["status"], "supported")
        self.assertFalse(sa.evaluate_checkpoint(self.cp(), [ok])["autoPass"])
        r = sa.evaluate_checkpoint(self.cp(remainingObligations=["timing"]), [ok])
        self.assertEqual((r["status"], r["remainingObligations"]), ("partial", ["timing"]))
        vac = sa.evaluate_assertion(inst(), summ(nonvacuousPassCount=0, vacuousCount=5))
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [vac])["status"], "vacuous_only")
        unk = sa.evaluate_assertion(inst(), summ(attemptCount=None))
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [unk])["status"], "unknown")

    def test_checkpoint_boundaries(self):
        a = sa.evaluate_assertion(inst(ref="i1"), summ())
        b = sa.evaluate_assertion(inst(ref="i2"), summ(ref="i2"))
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [a, b])["reason"], "aggregation_rule_not_approved")
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [a, b], dict(approved=False))["status"], "unknown")
        assume = sa.evaluate_assertion(inst("assume", "i3"), summ(ref="i3"))
        r = sa.evaluate_checkpoint(self.cp(), [assume])
        self.assertEqual(r["reason"], "no_assert_evidence")
        self.assertEqual(sa.evaluate_checkpoint(dict(id="c"), [a])["reason"], "checkpoint_needs_undefined")
        empty = self.cp(needs=dict(antecedent="a", observation="", completion=None))
        self.assertEqual(sa.evaluate_checkpoint(empty, [a])["missing"], ["observation", "completion"])

    RULE = dict(approved=True, ruleId="r1", source="docs/x", approvedBy="reviewer")

    def test_aggregation_provenance_and_undefined_content(self):
        a = sa.evaluate_assertion(inst(ref="i1"), summ())
        b = sa.evaluate_assertion(inst(ref="i2"), summ(ref="i2"))
        r = sa.evaluate_checkpoint(self.cp(), [a, b], dict(approved=True))
        self.assertEqual(r["reason"], "aggregation_rule_not_approved")
        self.assertEqual(r["problems"], ["missing_ruleId", "missing_source", "missing_approvedBy"])
        self.assertEqual(sa.validate_aggregation_rule(self.RULE), [])
        self.assertEqual(sa.validate_aggregation_rule(dict(self.RULE, source="")), ["missing_source"])
        # even a provenance-complete rule has no content defined by the spec: never met/failed/supported
        r = sa.evaluate_checkpoint(self.cp(), [a, b], self.RULE)
        self.assertEqual((r["status"], r["reason"]), ("unknown", "aggregation_rule_content_undefined"))
        bad = sa.evaluate_assertion(inst(ref="i2"), summ(ref="i2", failCount=1))
        r = sa.evaluate_checkpoint(self.cp(), [a, bad], self.RULE)
        self.assertEqual(r["status"], "unknown")
        self.assertEqual([s for _, s in r["perAssertion"]], ["nonvacuous_pass", "failed"])

    def test_checkpoint_matches_needs_against_evidence(self):
        ok = sa.evaluate_assertion(inst(), summ())
        r = sa.evaluate_checkpoint(self.cp(), [ok])
        self.assertEqual(r["needChecks"], dict(antecedent="satisfied", observation="satisfied", completion="satisfied"))
        self.assertEqual(sa.check_needs(dict(attemptCount=0, nonvacuousPassCount=0, failCount=0, pendingCount=0)),
                         dict(antecedent="unsatisfied", observation="unsatisfied", completion="satisfied"))
        self.assertEqual(sa.check_needs(dict(attemptCount=3, nonvacuousPassCount=0, failCount=0, pendingCount=1)),
                         dict(antecedent="unsatisfied", observation="satisfied", completion="unsatisfied"))
        self.assertEqual(sa.check_needs(dict(attemptCount=3, nonvacuousPassCount=None, failCount=0, pendingCount=None)),
                         dict(antecedent="unknown", observation="satisfied", completion="unknown"))

    def test_checkpoint_does_not_pass_on_inconsistent_or_missing_evidence(self):
        # a forged "nonvacuous_pass" whose counts do not support the needs must not become supported
        forged = dict(kind="assert", instanceRef="i1", status="nonvacuous_pass",
                      counts=dict(attemptCount=3, nonvacuousPassCount=0, failCount=0, pendingCount=1))
        r = sa.evaluate_checkpoint(self.cp(), [forged])
        self.assertEqual((r["status"], r["unmet"]), ("unmet_needs", ["antecedent", "completion"]))
        unknown = dict(forged, counts=dict(attemptCount=3, nonvacuousPassCount=None, failCount=0, pendingCount=0))
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [unknown])["reason"], "need_evidence_unknown")
        nocounts = dict(kind="assert", instanceRef="i1", status="nonvacuous_pass")
        self.assertEqual(sa.evaluate_checkpoint(self.cp(), [nocounts])["status"], "unknown")
        for kw in (dict(failCount=1), dict(nonvacuousPassCount=0, disabledCount=5), dict(attemptCount=0, nonvacuousPassCount=0)):
            res = sa.evaluate_assertion(inst(), summ(**kw))
            self.assertNotIn(sa.evaluate_checkpoint(self.cp(), [res])["status"], ("supported", "partial"))

    def test_single_assert_status_is_not_reordered(self):
        for kw, want in ((dict(failCount=1), "failed"), (dict(pendingCount=1), "pending"),
                         (dict(attemptCount=0, nonvacuousPassCount=0), "attempt0")):
            res = sa.evaluate_assertion(inst(), summ(**kw))
            self.assertEqual(sa.evaluate_checkpoint(self.cp(), [res])["status"], want)


if __name__ == "__main__":
    unittest.main()
