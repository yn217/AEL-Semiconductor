import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import performance_contract as pc

BASE = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="t", profileId="P1",
            baseSnapshotId="S1", instancePath=["top"], sourceAnchorRefs=["A1"])
Q = {"state": "known", "value": "0"}
METRIC = dict(BASE, id="M1", title="bw", kind="Metric", metricKind="bandwidth", unit="GB/s",
              eventStart="accept", eventEnd="accept", aggregation="mean", limit=Q,
              comparison="ge", scope="port")
WORKLOAD = dict(BASE, id="W1", title="w", kind="Workload", trafficPattern="burst", requestSize=Q,
                concurrency=Q, backpressure="none", workloadProfile="sat")
WINDOW = dict(BASE, id="T1", title="t", kind="MeasurementWindow", warmup=Q, start="a", end="b",
              includeIncomplete="unspecified", clockRef="CLK")
MEAS = dict(BASE, id="X1", title="x", kind="Measurement", metricRef="M1", sampleCount="0",
            value=Q, distribution=None, provenance="executionEvidence")


def run(*recs, profile="P1", snap="S1"):
    return pc.check_records([copy.deepcopy(r) for r in recs], profile, snap)


def status(res, rid):
    return res[rid]["status"]


class PerformanceContractTest(unittest.TestCase):
    def test_all_types_valid_and_zero_is_known(self):
        res = run(METRIC, WORKLOAD, WINDOW, MEAS)
        self.assertEqual({k: v["status"] for k, v in res.items()},
                         {"M1": "valid", "W1": "valid", "T1": "valid", "X1": "valid"})

    def test_missing_field_and_extra_field_invalid(self):
        m = dict(METRIC)
        del m["unit"]
        self.assertEqual(status(run(m), "M1"), "invalid")
        self.assertEqual(status(run(dict(METRIC, extra=1)), "M1"), "invalid")

    def test_unknown_state_has_no_value_and_zero_differs(self):
        self.assertEqual(status(run(dict(METRIC, limit={"state": "unknown"})), "M1"), "valid")
        self.assertEqual(status(run(dict(METRIC, limit={"state": "unknown", "value": "0"})), "M1"), "invalid")
        self.assertEqual(status(run(dict(METRIC, limit={"state": "known"})), "M1"), "invalid")

    def test_bad_enum_and_ids(self):
        self.assertEqual(status(run(dict(WINDOW, includeIncomplete="maybe")), "T1"), "invalid")
        self.assertEqual(status(run(dict(MEAS, metricRef="m1"), METRIC), "X1"), "invalid")
        self.assertEqual(status(run(dict(MEAS, sampleCount="-1"), METRIC), "X1"), "invalid")

    def test_profile_or_snapshot_change_is_stale(self):
        self.assertEqual(status(run(METRIC, profile="P2"), "M1"), "stale")
        self.assertEqual(status(run(METRIC, snap="S2"), "M1"), "stale")

    def test_measurement_unjudged_without_metric_or_value(self):
        self.assertEqual(status(run(MEAS), "X1"), "unjudged")
        self.assertEqual(status(run(MEAS, dict(WORKLOAD, id="M1")), "X1"), "unjudged")
        self.assertEqual(status(run(METRIC, dict(MEAS, value={"state": "unjudged"})), "X1"), "unjudged")
        self.assertEqual(status(run(METRIC, MEAS, profile="P2"), "X1"), "stale")

    def test_stale_metric_makes_measurement_unjudged(self):
        res = run(dict(METRIC, profileId="P0"), MEAS)
        self.assertEqual(status(res, "M1"), "stale")
        self.assertEqual(status(res, "X1"), "unjudged")

    def test_metric_from_another_instance_cannot_judge_measurement(self):
        res = run(dict(METRIC, instancePath=["other"]), MEAS)
        self.assertEqual(res["X1"], dict(status="unjudged", errors=["metricRef instance mismatch"]))

    def test_duplicate_id_invalid(self):
        self.assertEqual(status(run(METRIC, METRIC), "M1"), "invalid")


if __name__ == "__main__":
    unittest.main()
