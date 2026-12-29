"""REM-036: independent async FIFO oracle, gold vectors and fault controls (no RTL simulator needed)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reference"))
import async_fifo_oracle as af  # noqa: E402

GOLD = json.loads((Path(__file__).resolve().parents[1] / "contracts/async-fifo-oracle-gold.json").read_text("utf8"))


def to_events(rows):
    keys_w = ["en", "data", "ready", "full", "accept", "gray"]
    keys_r = ["en", "ready", "empty", "accept", "valid", "rdata", "gray"]
    out = []
    for row in rows:
        kind = row[0]
        if kind == "x":
            out.append({"t": row[1], "d": "x", "level": row[2]})
        elif kind == "w":
            e = dict(zip(keys_w, row[2:8]), t=row[1], d="w")
            e['peerReady'] = 1  # Independent gold assumes the peer is released.
            e["probe"] = int(len(row) > 8)
            out.append(e)
        else:
            e = dict(zip(keys_r, row[2:9]), t=row[1], d="r")
            e['peerReady'] = 1
            e["probe"] = int(len(row) > 9)
            out.append(e)
    return out


class GoldVectorTest(unittest.TestCase):
    def test_read_valid_is_clear_until_read_domain_is_ready(self):
        events = [dict(t=0, d='x', level=0), dict(t=1, d='x', level=1),
                  dict(t=2, d='r', en=0, ready=0, peerReady=0, empty=1, accept=0, valid=1, rdata=0, gray=0)]
        oracle = af.evaluate(events)
        self.assertEqual(oracle.verdict(), 'fail')
        self.assertTrue(any(f['requirementRefs'] == ['REQ-AF-006'] and 'valid' in f['reason']
                            for f in oracle.findings))

    def test_out_of_width_samples_and_invalid_probe_are_unknown(self):
        valid = to_events(GOLD["cases"][0]["events"])
        edge = next(i for i, event in enumerate(valid) if event["d"] in ("w", "r"))
        for field, value in (("gray", af.MOD), ("probe", "false"),
                             ("data" if valid[edge]["d"] == "w" else "rdata", 1 << af.DATA_WIDTH)):
            events = [dict(event) for event in valid]
            events[edge][field] = value
            with self.subTest(field=field):
                oracle = af.evaluate(events)
                self.assertEqual(oracle.verdict(), "unknown")
                self.assertTrue(any("invalid" in f["reason"] for f in oracle.findings))

    def test_gold_vectors(self):
        for case in GOLD["cases"]:
            with self.subTest(case["id"]):
                o = af.evaluate(to_events(case["events"]))
                self.assertEqual(o.verdict(), case["expect"], o.findings)
                if "reason" in case:
                    self.assertTrue(any(case["reason"] in f["reason"] for f in o.findings), o.findings)

    def test_both_directions_present(self):
        self.assertEqual({c["dir"] for c in GOLD["cases"]}, {"FW", "FR"})


class ControlRunTest(unittest.TestCase):
    def test_normal_control_passes_and_reaches_corners(self):
        total = {}
        for name, stim in af.scenarios().items():
            o = af.evaluate(af.simulate(af._norm(stim)))
            self.assertEqual(o.verdict(), "pass", (name, o.findings[:3]))
            for k, v in o.checked.items():
                total[k] = max(total.get(k, 0), v)
        self.assertEqual(total["max_occupancy"], af.DEPTH)
        self.assertGreater(total["empty_read_attempts"], 0)
        self.assertGreater(total["full_write_attempts"], 0)
        self.assertGreaterEqual(total["wraps"], 2)
        self.assertGreater(total["reset_with_data"], 0)

    def test_each_fault_is_killed_at_its_intended_checkpoint(self):
        for fault, (req, domain) in af.FAULTS.items():
            with self.subTest(fault):
                killed = [n for n, s in af.scenarios().items()
                          if any(af.detects(f, req, domain)
                                 for f in af.evaluate(af.simulate(af._norm(s), fault)).findings)]
                self.assertTrue(killed)

    def test_runner_writes_separate_logs(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(af.main(d), 0)
            self.assertNotIn("SURVIVED", (Path(d) / "fault_control.log").read_text("utf8"))
            self.assertNotIn("KILLED", (Path(d) / "normal_control.log").read_text("utf8"))

    def test_missing_normal_trace_cannot_pass_the_runner(self):
        with tempfile.TemporaryDirectory() as d, patch.object(af, "simulate", return_value=[]):
            self.assertEqual(af.main(d), 1)


if __name__ == "__main__":
    unittest.main()
