"""Pinned bandwidth/latency comparisons over synthetic contract records."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.performance_comparison_preview import compare_pinned


def fixture(unit="GB/s", value="2", metric="bandwidth"):
    head = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="test",
                profileId="P", baseSnapshotId="S", instancePath=["top"], sourceAnchorRefs=["A1"])
    q = dict(state="known", value="1")
    return dict(
        metric=dict(head, id="M", title="metric", kind="Metric", metricKind=metric, unit=unit,
                    eventStart="accept", eventEnd="response", aggregation="mean", limit=q,
                    comparison="ge", scope="port"),
        workload=dict(head, id="W", title="workload", kind="Workload", trafficPattern="burst",
                      requestSize=q, concurrency=q, backpressure="none", workloadProfile="steady"),
        window=dict(head, id="T", title="window", kind="MeasurementWindow", warmup=q,
                    start="a", end="b", includeIncomplete="exclude", clockRef="CLK"),
        measurement=dict(head, id="X", title="measurement", kind="Measurement", metricRef="M",
                         sampleCount="10", value=dict(state="known", value=value),
                         distribution=None, provenance="executionEvidence"))


class PerformanceComparisonPreviewTest(unittest.TestCase):
    def test_measurement_cannot_borrow_another_instance_metric(self):
        a, b = fixture(), fixture()
        b["measurement"]["instancePath"] = ["top", "other"]
        r = compare_pinned(a, b, ("S", "P"), ("S", "P"))
        self.assertEqual(r["status"], "unjudged")
        self.assertIn("instance differ", r["reasons"][0])

    def test_read_endpoint_requires_target_scope(self):
        import json
        from types import SimpleNamespace
        from sael.server.api_read import View
        view = View.__new__(View)
        view.model = SimpleNamespace(profile="P", diagnostics=[])
        view.snapshot, view.key = "S", b"test"
        record = dict(a=fixture(), b=fixture(), scopeA=["S", "P"], scopeB=["S", "P"])
        query = dict(profile="P", snapshot="S", records=json.dumps(record))
        status, response = view.get("/api/v1/performance-compare", query)
        self.assertEqual(status, 200)
        self.assertEqual(response["data"]["status"], "comparable")
        record["scopeB"] = ["old", "P"]
        self.assertEqual(view.get("/api/v1/performance-compare",
                                  dict(query, records=json.dumps(record)))[0], 409)

    def test_exact_units_and_read_only(self):
        a, b = fixture("GiB/s", "1"), fixture("GB/s", "1")
        before = deepcopy((a, b))
        r = compare_pinned(a, b, ("S", "P"), ("S", "P"))
        self.assertEqual((r["status"], r["ratio"]), ("comparable", "2097152/1953125"))
        self.assertEqual((a, b), before)

    def test_load_window_and_event_boundaries(self):
        a, b = fixture(), fixture()
        b["workload"]["concurrency"]["value"] = "8"
        b["window"]["end"] = "c"
        b["metric"]["eventEnd"] = "complete"
        self.assertEqual(compare_pinned(a, b, ("S", "P"), ("S", "P"))["status"], "not_comparable")
        r = compare_pinned(a, b, ("S", "P"), ("S", "P"),
                           dict(workload="equivalent load", window="same interval", observation="same edge"))
        self.assertEqual(r["status"], "not_comparable")

    def test_scope_missing_value_and_dimension(self):
        a, b = fixture(), fixture()
        self.assertEqual(compare_pinned(a, b, ("other", "P"), ("S", "P"))["status"], "unjudged")
        b["measurement"]["sampleCount"] = "0"
        self.assertEqual(compare_pinned(a, b, ("S", "P"), ("S", "P"))["status"], "unjudged")
        b = fixture("ns")
        self.assertEqual(compare_pinned(a, b, ("S", "P"), ("S", "P"),
                                        dict(unit=dict(factor="1", basis="not a valid conversion")))["status"],
                         "not_comparable")

    def test_unknown_and_cycles_need_basis(self):
        a, b = fixture("cycles", metric="latency"), fixture("ns", metric="latency")
        self.assertEqual(compare_pinned(a, b, ("S", "P"), ("S", "P"))["status"], "unjudged")
        self.assertEqual(compare_pinned(a, b, ("S", "P"), ("S", "P"),
                         cycle_domains=("CLK", "CLK"))["status"], "unjudged")
        clock = dict(ref="CLK", revision=1, period=2, unit="ns")
        r = compare_pinned(a, b, ("S", "P"), ("S", "P"),
                           cycle_domains=(clock, dict(clock)))
        self.assertEqual((r["status"], r["ratio"]), ("comparable", "2/1"))
        self.assertEqual(compare_pinned(a, b, ("S", "P"), ("S", "P"),
                         cycle_domains=(clock, dict(clock, revision=2)))["status"], "not_comparable")
        a, b = fixture("vendor"), fixture("GB/s")
        self.assertEqual(compare_pinned(a, b, ("S", "P"), ("S", "P"))["status"], "not_comparable")

    def test_picoseconds_are_exact(self):
        a, b = fixture("ps", "500", "latency"), fixture("ns", "1", "latency")
        r = compare_pinned(a, b, ("S", "P"), ("S", "P"))
        self.assertEqual((r["status"], r["ratio"]), ("comparable", "1/2"))


if __name__ == "__main__":
    unittest.main()
