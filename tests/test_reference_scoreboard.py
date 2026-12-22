"""#433: scoreboard matching (docs/64 §9.2, SB-D01..D06). Provisional fixtures, not product results."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reference_scoreboard as sb


def board(**kw):
    p = dict(orderingRule=dict(sameId="ordered", crossId="free"), resetRule="flush", timeoutRule=dict(deadline=10),
             fieldRules={})
    p.update(kw)
    return sb.Scoreboard(p)


def cls(s):
    return [r["classification"] for r in s.results]


class Scoreboard(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
