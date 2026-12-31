import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import performance_view as pv

B = dict(id="B1", metricRef="M1", limit=16, comparison=">=", aggregation="mean", unit="GB/s")
M = dict(id="X1", metricRef="M1", value=16, aggregation="mean", unit="GB/s", sampleCount=5, snapshot="s1", profile="p")


class ViewTests(unittest.TestCase):
    def test_stale_budget_and_invalid_sample_count_never_pass(self):
        row = pv.budget_vs_measured([dict(B, snapshot='old')], [M], 's1', 'p')[0]
        self.assertEqual((row['status'], row['reason']), ('unknown', 'stale_budget_snapshot_or_profile'))
        self.assertEqual(self.rows(sampleCount=-1)[0]['status'], 'unknown')
        self.assertEqual(pv.budget_vs_measured([dict(B, unit=None)], [M], 's1', 'p')[0]['status'], 'unknown')

    def rows(self, **kw):
        return pv.budget_vs_measured([B], [dict(M, **kw)], "s1", "p")

    def test_pass_boundary_and_fail(self):
        self.assertEqual(self.rows()[0]["status"], "pass")
        self.assertEqual(self.rows(value=15.9)[0]["status"], "fail")

    def test_unknown_cases(self):
        for kw, reason in [(dict(aggregation="max"), "aggregation_mismatch"), (dict(snapshot="s0"), "stale_snapshot_or_profile"),
                           (dict(profile="q"), "stale_snapshot_or_profile"), (dict(unit="MB/s"), "unit_mismatch"),
                           (dict(sampleCount=0), "measurement_undefined"), (dict(value=None), "measurement_undefined")]:
            r = self.rows(**kw)[0]
            self.assertEqual((r["status"], r["reason"]), ("unknown", reason))
        self.assertEqual(pv.budget_vs_measured([B], [], "s1", "p")[0]["reason"], "measurement_missing")
        self.assertEqual(pv.budget_vs_measured([dict(B, limit=None)], [M], "s1", "p")[0]["reason"], "budget_undefined")

    def test_percentile_and_latency_basis_must_be_declared(self):
        p99 = dict(B, aggregation="p99", percentileMethod="nearest-rank")
        self.assertEqual(pv.budget_vs_measured([dict(B, aggregation="p99")], [dict(M, aggregation="p99")], "s1", "p")[0]["reason"],
                         "percentile-method-required")
        self.assertEqual(pv.budget_vs_measured([p99], [dict(M, aggregation="p99", percentileMethod="linear")], "s1", "p")[0]["reason"],
                         "percentile-method-required")
        ok = pv.budget_vs_measured([p99], [dict(M, aggregation="p99", percentileMethod="nearest-rank")], "s1", "p")[0]
        self.assertEqual(ok["status"], "pass")
        lat = dict(B, unit="ns", aggregation="max", limit=100, comparison="<=")
        m_lat = dict(M, unit="ns", aggregation="max", value=90)
        self.assertEqual(pv.budget_vs_measured([lat], [m_lat], "s1", "p")[0]["reason"], "latency-basis-required")
        ok = pv.budget_vs_measured([dict(lat, latencyBasis="request-accept")],
                                   [dict(m_lat, latencyBasis="request-accept")], "s1", "p")[0]
        self.assertEqual(ok["status"], "pass")

    def test_uppercase_percentile_and_ps_latency_are_judged_by_declaration(self):
        p99 = dict(B, aggregation="P99", percentileMethod="linear")
        self.assertEqual(pv.budget_vs_measured([dict(B, aggregation="P99")], [dict(M, aggregation="P99")], "s1", "p")[0]["reason"],
                         "percentile-method-required")
        self.assertEqual(pv.budget_vs_measured([p99], [dict(M, aggregation="P99", percentileMethod="linear")], "s1", "p")[0]["status"],
                         "pass")
        ps = dict(B, unit="ps", aggregation="max", limit=100, comparison="<=")
        self.assertEqual(pv.budget_vs_measured([ps], [dict(M, unit="ps", aggregation="max", value=90)], "s1", "p")[0]["reason"],
                         "latency-basis-required")

    def test_cycle_budget_needs_matching_clock_domain(self):
        cyc = dict(B, unit="cycles", aggregation="max", limit=100, comparison="<=", clockDomain="clk_a",
                   latencyBasis="request-response")
        m_cyc = dict(M, unit="cycles", aggregation="max", value=90, latencyBasis="request-response")
        self.assertEqual(pv.budget_vs_measured([cyc], [dict(m_cyc, clockDomain="clk_b")], "s1", "p")[0]["reason"],
                         "clock-domain-required")
        self.assertEqual(pv.budget_vs_measured([cyc], [dict(m_cyc, clockDomain="clk_a")], "s1", "p")[0]["status"], "pass")

    def test_zero_is_not_missing(self):
        self.assertEqual(self.rows(value=0)[0]["status"], "fail")

    def test_distribution(self):
        d = pv.distribution([1, 2, 3, 4], bins=2)
        self.assertEqual((d["counts"], d["min"], d["max"]), ([2, 2], "1", "4"))
        self.assertEqual(pv.distribution([5, 5], bins=3)["counts"], [2, 0, 0])
        self.assertEqual(pv.distribution([])["status"], "unknown")
        self.assertEqual(pv.distribution([1, "x"])["status"], "unknown")

    def test_timeline(self):
        t = pv.timeline([dict(id="b", requestNs=5, responseNs=9), dict(id="a", requestNs=1),
                         dict(id="c"), dict(id="d", requestNs=7, responseNs=3)])
        self.assertEqual([r["id"] for r in t["items"]], ["a", "b", "d"])
        self.assertEqual([r["status"] for r in t["items"]], ["incomplete", "complete", "incomplete"])
        self.assertEqual((t["items"][1]["latencyNs"], t["items"][1]["latencyBasis"]), ("4", "request-response"))
        self.assertIsNone(t["items"][0]["latencyBasis"])
        self.assertEqual(t["unknown"], [dict(id="c", reason="request_time_missing")])

    def test_stall_causality_needs_evidence(self):
        c = pv.stall_candidates([dict(resource="fifo", sourceAnchorRefs=["A1"]), dict(resource="fifo", evidenceRefs=["E1"]),
                                 dict(resource="bus"), dict(resource=None)])
        self.assertEqual(c[0]["anchorRefs"], ["A1"])
        self.assertEqual([(g["resource"], g["causality"], g["label"]) for g in c],
                         [("fifo", "evidenced", "candidate"), ("bus", "unknown", "candidate")])

    def test_build_view_requires_snapshot_profile(self):
        with self.assertRaises(ValueError):
            pv.build_view({}, "", "p")
        v = pv.build_view({"budgets": [B], "measurements": [M]}, "s1", "p")
        self.assertEqual(v["distribution"]["status"], "unknown")
        self.assertEqual(v["budgets"][0]["status"], "pass")


if __name__ == "__main__":
    unittest.main()
