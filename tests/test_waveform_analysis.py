from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import waveform_analysis as wa

COV = [(0, 100)]
EV = [
    {"signalId": "d", "tick": 10, "value": "x"},
    {"signalId": "d", "tick": 20, "value": "0", "sequenceWithinTick": 0},
    {"signalId": "d", "tick": 20, "value": "1", "sequenceWithinTick": 1},
    {"signalId": "z", "tick": 5, "value": "z"},
    {"signalId": "r", "tick": 30, "value": "1", "region": "active"},
]


def ev(sig, tick, mode, cov=COV, **kw):
    return wa.evaluate(EV, sig, tick, mode=mode, covered_ranges=cov, **kw)


class Evaluate(unittest.TestCase):
    def test_xz_preserved(self):
        self.assertEqual(ev("d", 15, "post")["value"], "x")
        self.assertEqual(ev("z", 50, "post")["value"], "z")

    def test_pre_and_post_same_tick_keep_order_without_region(self):
        pre, post = ev("d", 20, "pre"), ev("d", 20, "post")
        self.assertEqual(pre["value"], "x")
        self.assertEqual(post["value"], "1")
        self.assertEqual([c["value"] for c in post["changesAtTick"]], ["0", "1"])
        self.assertFalse(post["regionInferred"])
        self.assertTrue(all(c["region"] is None for c in post["changesAtTick"]))

    def test_region_not_inferred(self):
        self.assertEqual(ev("d", 20, "region", region="active")["reason"], "region-not-evidenced")
        self.assertEqual(ev("d", 20, "region")["reason"], "region-not-specified")
        self.assertEqual(ev("r", 30, "region", region="active")["value"], "1")
        self.assertEqual(ev("r", 30, "region", region="nba")["status"], "unknown")

    def test_boundaries(self):
        self.assertEqual(ev("d", 0, "pre")["reason"], "no-prior-observation")
        self.assertEqual(ev("d", 5, "post")["reason"], "uninitialized")
        self.assertEqual(ev("d", 10, "pre")["reason"], "uninitialized")

    def test_dump_gap_not_filled(self):
        cov = [(0, 30), (60, 100)]
        self.assertEqual(ev("d", 40, "post", cov)["reason"], "dump-gap")
        self.assertEqual(ev("d", 60, "post", cov)["reason"], "uninitialized")

    def test_invalid_mode(self):
        with self.assertRaises(ValueError):
            ev("d", 1, "bogus")


class Correspond(unittest.TestCase):
    def test_ns_ps_equal(self):
        self.assertEqual(wa.convert_tick(1, "1ns", "1ps"), 1000)
        self.assertEqual(wa.convert_tick(1000, "1ps", "1ns"), 1)

    def test_non_aligned_unknown(self):
        self.assertIsNone(wa.convert_tick(1, "1ps", "1ns"))
        self.assertEqual(wa.correspond(1, "1ps", "1ns")["status"], "unknown")

    def test_causal_link(self):
        link = {"from": 1, "to": 7, "evidence": "ref"}
        r = wa.correspond(1, "1ps", "1ns", causal_links=[link])
        self.assertEqual((r["tick"], r["basis"]), (7, "causal-link"))
        r = wa.correspond(1, "1ps", "1ns", causal_links=[{"from": 1, "to": 7}])
        self.assertEqual(r["status"], "unknown")

    def test_invalid_inputs(self):
        for bad in ("0ns", "ns", "1 km"):
            with self.assertRaises(ValueError):
                wa.unit_fs(bad)
        with self.assertRaises(ValueError):
            wa.absolute_fs(-1, "1ns")


class Edge(unittest.TestCase):
    A = {"runId": "r1", "sourceDigest": "s", "tickUnit": "1ns"}

    def test_profile_mismatch(self):
        for key, val in (("sourceDigest", "other"), ("runId", "r2")):
            b = {**self.A, key: val}
            r = wa.evaluate_at_edge(EV, self.A, b, "d", 20, mode="post", covered_ranges=COV)
            self.assertEqual(r["reason"], "artifact-mismatch")

    def test_cross_unit_edge(self):
        a = {**self.A, "tickUnit": "1ns"}
        b = {**self.A, "tickUnit": "1ps"}
        r = wa.evaluate_at_edge(EV, a, b, "d", 1, mode="pre", covered_ranges=[(0, 5000)])
        self.assertEqual(r["correspondence"], "absolute-time")
        self.assertEqual(r["tick"], 1000)
        self.assertEqual((r["status"], r["value"]), ("known", "1"))

    def test_cross_unit_not_aligned(self):
        a = {**self.A, "tickUnit": "1ps"}
        r = wa.evaluate_at_edge(EV, a, self.A, "d", 1, mode="post", covered_ranges=COV)
        self.assertEqual(r["reason"], "not-aligned-to-target-tick")


if __name__ == "__main__":
    unittest.main()
