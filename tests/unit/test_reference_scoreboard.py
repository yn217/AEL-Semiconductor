"""#433: scoreboard matching (docs/64 §9.2, SB-D01..D06). Provisional fixtures, not product results."""
import json
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import reference_scoreboard as sb
from reference_scoreboard import assess_independence, classify_evidence, cross_references, runner_decision


def board(**kw):
    p = dict(orderingRule=dict(sameId="ordered", crossId="free"), resetRule="flush", timeoutRule=dict(deadline=10),
             fieldRules=dict(d=dict(metric="exact"), e=dict(metric="exact")))
    p.update(kw)
    return sb.Scoreboard(p)


def cls(s):
    return [r["classification"] for r in s.results]


class Scoreboard(unittest.TestCase):
    def test_indexed_out_of_order_responses_and_duplicate(self):
        s = board()
        for i in range(2000):
            s.accept(str(i), {"d": i}, "spec")
        for i in reversed(range(2000)):
            s.respond(str(i), {"d": i})
        self.assertEqual(cls(s), ["match"] * 2000)
        self.assertEqual(s.respond("42", {"d": 42})["classification"], "duplicate")
        self.assertEqual(s.finish(1), [])

    def test_match(self):
        s = board()
        s.accept("A", {"d": 1}, "spec")
        s.respond("A", {"d": 1})
        self.assertEqual(cls(s), ["match"])
        self.assertEqual(s.finish(1), [])

    def test_dut_derived_expectation_rejected(self):  # SB-D06
        with self.assertRaises(ValueError):
            board().accept("A", {"d": 1}, "dut_output")

    def test_d01_same_id_reverse_is_violation(self):
        s = board()
        s.accept("A", {"d": 1}, "spec")
        s.accept("A", {"d": 2}, "spec")
        s.respond("A", {"d": 2})
        self.assertEqual(cls(s), ["order_violation"])

    def test_d02_cross_id_reverse_is_legal(self):
        s = board()
        s.accept("A", {"d": 1}, "spec")
        s.accept("B", {"d": 2}, "spec")
        s.respond("B", {"d": 2})
        self.assertEqual(cls(s), ["match"])

    def test_cross_id_ordered_and_unstated(self):
        s = board(orderingRule=dict(sameId="ordered", crossId="ordered"))
        s.accept("A", {}, "spec"); s.accept("B", {}, "spec"); s.respond("B", {})
        self.assertEqual(cls(s), ["order_violation"])
        s = board(orderingRule=dict(sameId="ordered"))
        s.accept("A", {}, "spec"); s.accept("B", {}, "spec"); s.respond("B", {})
        self.assertEqual(cls(s), ["unknown"])

    def test_d03_extra_and_duplicate_separated(self):
        s = board()
        s.accept("A", {"d": 1}, "spec")
        s.respond("A", {"d": 1})
        s.respond("A", {"d": 1})
        s.respond("Z", {"d": 9})
        self.assertEqual(cls(s), ["match", "duplicate", "extra"])

    def test_value_mismatch_and_missing_field(self):
        s = board()
        s.accept("A", {"d": 1, "e": 2}, "spec")
        r = s.respond("A", {"d": 5})
        self.assertEqual(r["classification"], "value_mismatch")
        self.assertEqual({m["field"] for m in r["fieldMismatches"]}, {"d", "e"})

    def test_d04_unmatched_not_missing_before_timeout_or_end(self):
        s = board()
        s.accept("A", {}, "spec", time=0)
        self.assertEqual(s.finish(5)[0]["status"], "pending")
        self.assertEqual(s.finish(10)[0]["status"], "missing")
        self.assertEqual(s.finish(5, terminated=True)[0]["status"], "missing_candidate")

    def test_d05_reset_flush_does_not_match_old_epoch_response(self):
        s = board()
        s.accept("A", {"d": 1}, "spec")
        s.reset()
        s.accept("A", {"d": 1}, "spec")
        r = s.respond("A", {"d": 1}, epoch=0)
        self.assertEqual(r["classification"], "stale_epoch")
        self.assertEqual(cls(s), ["flushed", "stale_epoch"])
        self.assertEqual(s.respond("A", {"d": 1})["classification"], "match")

    def test_reset_rule_unstated_is_unknown(self):
        s = board(resetRule=None)
        s.accept("A", {}, "spec")
        s.reset()
        self.assertEqual(s.respond("A", {}, epoch=0)["classification"], "match")  # still pending, unresolved flush
        s = board(resetRule=None)
        s.accept("A", {}, "spec"); s.reset()
        self.assertEqual(s.finish(99)[0]["status"], "unknown")
        s2 = board(resetRule=None)
        s2.reset()
        self.assertEqual(s2.respond("A", {}, epoch=0)["classification"], "unknown")

    def test_unordered_same_id_ambiguous_not_arbitrary(self):
        s = board(orderingRule=dict(sameId="unordered", crossId="free"))
        s.accept("A", {"d": 1}, "spec"); s.accept("A", {"d": 1}, "spec")
        self.assertEqual(s.respond("A", {"d": 1})["classification"], "ambiguous")
        s = board(orderingRule=dict(sameId="unordered", crossId="free"))
        s.accept("A", {"d": 1}, "spec"); s.accept("A", {"d": 2}, "spec")
        self.assertEqual(s.respond("A", {"d": 2})["classification"], "match")

    def test_same_id_ordering_unstated_is_unknown(self):
        s = board(orderingRule={})
        s.accept("A", {"d": 1}, "spec"); s.accept("A", {"d": 2}, "spec")
        self.assertEqual(s.respond("A", {"d": 2})["classification"], "unknown")

    def test_numeric_metrics(self):
        rules = dict(x=dict(metric="abs", limit=0.5), y=dict(metric="rel", limit=0.1))
        s = board(fieldRules=rules)
        s.accept("A", {"x": 1.0, "y": 100.0}, "spec"); s.accept("B", {"x": 1.0, "y": 100.0}, "spec")
        self.assertEqual(s.respond("A", {"x": 1.5, "y": 110.0})["classification"], "match")  # boundary inclusive
        self.assertEqual(s.respond("B", {"x": 1.6, "y": 110.0})["classification"], "value_mismatch")

    def test_field_without_comparison_rule_is_unknown(self):
        s = board(fieldRules=dict(d=dict(metric="exact")))
        s.accept("A", {"d": 1, "x": 2}, "spec")
        self.assertEqual(s.respond("A", {"d": 1, "x": 2})["classification"], "unknown")
        s = board(fieldRules=dict(d=dict(metric="exact"), x=dict(metric="exact")))
        s.accept("B", {"d": 1, "x": 2}, "spec")
        self.assertEqual(s.respond("B", {"d": 1, "x": 2})["classification"], "match")

    def test_numeric_unstated_limits_unknown(self):
        s = board(fieldRules=dict(x=dict(metric="abs")))
        s.accept("A", {"x": 1.0}, "spec")
        self.assertEqual(s.respond("A", {"x": 1.0})["classification"], "unknown")
        s = board(fieldRules=dict(x=dict(metric="rel", limit=0.1)))
        s.accept("A", {"x": 0.0}, "spec")
        self.assertEqual(s.respond("A", {"x": 0.0})["classification"], "unknown")
        s = board(fieldRules=dict(x=dict(metric="rel", limit=0.1, zeroReferencePolicy="exact")))
        s.accept("A", {"x": 0.0}, "spec")
        self.assertEqual(s.respond("A", {"x": 0.0})["classification"], "match")

    def test_nan_only_by_explicit_policy(self):
        nan = float("nan")
        s = board()
        s.accept("A", {"x": nan}, "spec")
        self.assertEqual(s.respond("A", {"x": nan})["classification"], "unknown")
        s = board(fieldRules=dict(x=dict(specialValuePolicy="nan_equal")))
        s.accept("A", {"x": nan}, "spec"); s.accept("B", {"x": nan}, "spec")
        self.assertEqual(s.respond("A", {"x": nan})["classification"], "match")
        self.assertEqual(s.respond("B", {"x": 1.0})["classification"], "value_mismatch")


class ScoreboardGap(unittest.TestCase):
    def test_expectation_copied_from_dut_rejected(self):
        s = board()
        obj = {"d": 1}
        s.respond("A", obj)
        with self.assertRaises(ValueError):
            s.accept("A", obj, "spec")
        with self.assertRaises(ValueError):
            s.accept("A", {"d": 1}, "spec")  # copy of an unclaimed (extra) response
        s.accept("A", {"d": 2}, "spec")  # independent expectation is fine

    def test_claimed_response_does_not_block_later_expectation(self):
        s = board()
        s.accept("A", {"d": 1}, "spec")
        s.respond("A", {"d": 1})
        s.accept("A", {"d": 1}, "spec")

    def test_ulp_metric(self):
        r = dict(metric="ulp", limit=1, format="float64")
        one = 1.0
        nxt = math.nextafter(one, 2.0)
        far = math.nextafter(nxt, 2.0)
        self.assertEqual(sb._compare_field(r, one, nxt)[0], "ok")
        self.assertEqual(sb._compare_field(r, one, far)[0], "mismatch")
        self.assertEqual(sb._compare_field(r, 0.0, -0.0)[0], "ok")
        self.assertEqual(sb._compare_field(dict(metric="ulp", format="float64"), one, nxt)[0], "unknown")
        self.assertEqual(sb._compare_field(dict(metric="ulp", limit=1), one, nxt)[0], "unknown")
        self.assertEqual(sb._compare_field(r, 1, 1)[0], "unknown")

    def test_bit_exact_metric(self):
        r = dict(metric="bit_exact")
        self.assertEqual(sb._compare_field(r, 0x5A, 0x5A)[0], "ok")
        self.assertEqual(sb._compare_field(r, 0x5A, 0x5B)[0], "mismatch")
        self.assertEqual(sb._compare_field(r, 0.0, -0.0)[0], "mismatch")
        self.assertEqual(sb._compare_field(r, 1.5, 1.5)[0], "ok")
        self.assertEqual(sb._compare_field(r, 1, 1.0)[0], "mismatch")

    def test_error_budget_domain(self):
        r = dict(metric="abs", limit=0.5, domain=dict(min=-1.0, max=1.0))
        self.assertEqual(sb._compare_field(r, 0.5, 0.9)[0], "ok")
        self.assertEqual(sb._compare_field(r, 2.0, 2.1)[0], "unknown")

    def test_mean_error_cannot_satisfy_max_requirement(self):
        b = dict(metric="abs", limit=0.5, statistic="max")
        self.assertEqual(sb.check_error_budget(b, dict(max=0.4))["status"], "ok")
        self.assertEqual(sb.check_error_budget(b, dict(max=0.6, mean=0.1))["status"], "mismatch")
        self.assertEqual(sb.check_error_budget(b, dict(mean=0.1))["status"], "unknown")
        self.assertEqual(sb.check_error_budget(dict(limit=0.5), dict(max=0.1))["status"], "unknown")
        self.assertEqual(sb.check_error_budget(dict(b, statistic="mean"), dict(mean=0.5))["status"], "ok")

    def test_reset_retain_matches_old_epoch_response(self):
        s = board(resetRule="retain")
        s.accept("A", {"d": 1}, "spec")
        s.reset()
        self.assertEqual(s.finish(1)[0]["status"], "pending")
        self.assertEqual(s.respond("A", {"d": 1}, epoch=0)["classification"], "match")
        self.assertEqual(s.respond("A", {"d": 1}, epoch=0)["classification"], "duplicate")
        s = board(resetRule="retain")
        s.reset()
        self.assertEqual(s.respond("A", {"d": 1}, epoch=0)["classification"], "extra")

    def test_profile_difference_is_unknown_and_keeps_expectation(self):
        s = board()
        s.accept("A", {"d": 1}, "spec", profile_id="p1")
        r = s.respond("A", {"d": 1}, profile_id="p2")
        self.assertEqual(r["classification"], "unknown")
        self.assertEqual(s.finish(1)[0]["status"], "pending")
        self.assertEqual(s.respond("A", {"d": 1}, profile_id="p1")["classification"], "match")
        s.accept("B", {"d": 1}, "spec")
        self.assertEqual(s.respond("B", {"d": 1}, profile_id="p2")["classification"], "match")  # profile unstated

    def test_fifo_oracle_connection(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import run_fifo_decisions as rfd
        rows = json.loads(rfd.ORACLE.read_text(encoding="utf8"))["rows"]
        observed = {r["id"]: dict(r["expected"]) for r in rows}
        results, left = rfd.score_decisions(observed)
        self.assertEqual({r["classification"] for r in results}, {"match"})
        self.assertEqual(len(results), len(rows))
        self.assertEqual(left, [])
        bad = dict(observed)
        first = rows[0]["id"]
        bad[first] = dict(bad[first], post_occupancy=bad[first]["post_occupancy"] + 1)
        results, _ = rfd.score_decisions(bad)
        self.assertEqual([r["classification"] for r in results].count("value_mismatch"), 1)
        del bad[first]
        results, left = rfd.score_decisions(bad)
        self.assertEqual([x["status"] for x in left], ["missing_candidate"])

    def test_fifo_run_output_is_judged_by_scoreboard(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import run_fifo_decisions as rfd
        rows = json.loads(rfd.ORACLE.read_text(encoding="utf8"))["rows"]

        def line(row, values):
            i, e = row["input"], values
            return "ROW_OBS %s %d %d %d %d %d %d %d %d" % (row["id"], i["rst_n"], i["pre_occupancy"], i["wr_en"],
                                                       i["rd_en"], e["wr_accept"], e["rd_accept"],
                                                       e["post_occupancy"], e["post_rd_valid"])
        output = "\n".join(line(r, r["expected"]) for r in rows)
        board = rfd.decision_scoreboard(rfd.decision_observations(rows, output))
        self.assertEqual({r["classification"] for r in board["results"]}, {"match"})
        self.assertEqual(board["pending"], [])
        wrong = dict(rows[0]["expected"], rd_accept=1 - rows[0]["expected"]["rd_accept"])
        output = "\n".join([line(rows[0], wrong)] + [line(r, r["expected"]) for r in rows[1:]])
        board = rfd.decision_scoreboard(rfd.decision_observations(rows, output))
        self.assertEqual([r["classification"] for r in board["results"]].count("value_mismatch"), 1)
        self.assertEqual(board["pending"], [])


MODEL = dict(versionDigest="v2", sharedImplementationDigests=[], derivedFromDut=False, rtlDependencies=[])


class ReferenceScoreboardTest(unittest.TestCase):
    def test_independence(self):
        self.assertEqual(assess_independence(MODEL, ["d1"])["status"], "no_recorded_dependency")
        self.assertFalse(assess_independence(MODEL, [])["independentOracle"])
        shared = assess_independence(dict(MODEL, sharedImplementationDigests=["d1"]), ["d1"])
        self.assertEqual(shared["status"], "risk")
        self.assertEqual(assess_independence(dict(MODEL, derivedFromDut=True), [])["status"], "risk")  # SB-D06
        self.assertEqual(assess_independence(dict(MODEL, rtlDependencies=["rtl/a.sv"]), [])["status"], "risk")
        self.assertEqual(assess_independence({}, [])["status"], "unknown")
        self.assertEqual(assess_independence(dict(MODEL, sharedImplementationDigests=["d2"]), ["d1"])["status"],
                         "no_recorded_dependency")

    def test_evidence_staleness(self):
        ev = dict(status="pass", snapshotId="s", profileId="p", modelVersionDigest="v2")
        check = lambda e, s="s", p="p": classify_evidence(e, MODEL, s, p)["state"]
        self.assertEqual(check(ev), "current")
        self.assertEqual(check(dict(ev, modelVersionDigest="v1")), "stale")
        self.assertTrue(classify_evidence(dict(ev, modelVersionDigest="v1"), MODEL, "s", "p")["kept"])
        self.assertEqual(check(ev, s="t"), "excluded")
        self.assertEqual(check(ev, p="q"), "excluded")
        self.assertEqual(check(dict(ev, demo=True)), "excluded")
        self.assertEqual(check(dict(ev, status="not_run")), "excluded")
        self.assertEqual(check({k: v for k, v in ev.items() if k != "modelVersionDigest"}), "unknown")
        self.assertEqual(classify_evidence(ev, {}, "s", "p")["state"], "unknown")

    def test_cross_references(self):
        entries = [dict(id="F", refs=["M"]), dict(id="M", refs=["S"]), dict(id="S", refs=["E", "A"]),
                   dict(id="E"), dict(id="A", refs=["X"])]
        result = cross_references(entries)
        self.assertEqual(result["links"]["S"], ["A", "E", "M"])
        self.assertEqual(result["links"]["E"], ["S"])
        self.assertEqual(result["dangling"], [dict(source="A", ref="X")])
        self.assertEqual(cross_references([]), dict(links={}, dangling=[]))

    def test_runner(self):
        self.assertFalse(runner_decision(None)["allowed"])
        self.assertFalse(runner_decision(dict(permitted=True, phase="mvp"))["allowed"])
        self.assertFalse(runner_decision(dict(permitted=False, phase="later"))["allowed"])
        self.assertTrue(runner_decision(dict(permitted=True, phase="later"))["allowed"])


if __name__ == "__main__":
    unittest.main()
