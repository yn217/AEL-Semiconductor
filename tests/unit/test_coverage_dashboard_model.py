from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from coverage_dashboard_model import combine, metric_slice, rate, scope_digest

P = "POL-1"


def mk(statuses, kind="pass", scope=None, policy=P, start=0):
    return metric_slice(scope or {"profile": "p"}, kind,
                        [dict(ref=f"M{start + i}", status=s) for i, s in enumerate(statuses)], policy)


class MetricSliceTest(unittest.TestCase):
    def test_counts_and_rate(self):
        s = mk(["met", "met", "unmet", "excluded", "unknown", "stale", "synthetic"])
        self.assertEqual((s["numerator"], s["denominator"]), (2, 3))
        self.assertEqual((s["excludedCount"], s["unknownCount"], s["staleCount"], s["syntheticCount"]), (1, 1, 1, 1))
        self.assertEqual(len(s["memberRefs"]), 7)
        self.assertAlmostEqual(rate(s), 2 / 3)

    def test_zero_or_missing_denominator_has_no_rate(self):
        for statuses in ([], ["unknown", "excluded"]):
            s = mk(statuses)
            self.assertNotIn("denominator", s)
            self.assertIsNone(rate(s))
        self.assertIsNone(rate(dict(denominator=0, numerator=0)))

    def test_unmeasured_is_not_zero_hit(self):
        s = mk(["unknown"], kind="measured")
        self.assertNotIn("numerator", s)
        self.assertEqual(s["unknownCount"], 1)

    def test_stale_and_synthetic_never_count(self):
        s = mk(["met", "stale", "synthetic"])
        self.assertEqual((s["numerator"], s["denominator"]), (1, 1))

    def test_plan_approval_and_run_pass_independent(self):
        plan = mk(["met", "met"], kind="plan_approved")
        run = mk(["unknown", "unknown"], kind="run_pass")
        self.assertEqual(rate(plan), 1.0)
        self.assertIsNone(rate(run))
        with self.assertRaises(ValueError):
            combine([plan, run])

    def test_waiver_does_not_convert_fail(self):
        s = metric_slice({}, "pass", [dict(ref="A", status="unmet", waiverRef="W-1")], P)
        self.assertEqual((s["numerator"], s["denominator"]), (0, 1))

    def test_combine_same_metric_sums_not_averages(self):
        a, b = mk(["met", "unmet"]), mk(["met"], start=10)
        c = combine([a, b])
        self.assertEqual((c["numerator"], c["denominator"]), (2, 3))

    def test_combine_rejects_different_profile_policy_and_duplicates(self):
        a = mk(["met"])
        for other in (mk(["met"], scope={"profile": "q"}, start=5), mk(["met"], policy="POL-2", start=5)):
            with self.assertRaises(ValueError):
                combine([a, other])
        with self.assertRaises(ValueError):
            combine([a, a])
        with self.assertRaises(ValueError):
            combine([])

    def test_invalid_input(self):
        for bad in ([dict(ref="A", status="pass")], [dict(ref="A", status="met"), dict(ref="A", status="met")],
                    [dict(status="met")]):
            with self.assertRaises(ValueError):
                metric_slice({}, "k", bad, P)
        with self.assertRaises(ValueError):
            metric_slice({}, "", [], P)
        with self.assertRaises(ValueError):
            metric_slice({}, "k", [], None)

    def test_scope_digest_stable(self):
        self.assertEqual(scope_digest({"a": 1, "b": 2}), scope_digest({"b": 2, "a": 1}))
        self.assertNotEqual(scope_digest({"a": 1}), scope_digest({"a": 2}))


if __name__ == "__main__":
    unittest.main()
