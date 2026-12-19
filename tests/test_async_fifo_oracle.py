"""Independent async FIFO oracle (L29, REM-036): oracle rules and RTL fault controls."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import async_fifo_oracle as oracle


def trace(*lines):
    return oracle.parse("\n".join(lines))


def failed(events):
    return sorted({f["checkpointId"] for f in oracle.judge("unit", events)[0]})


READY = ("A 0 0", "A 1 1")


class OracleRuleTest(unittest.TestCase):
    """Hand-written port traces, no simulator: the rules themselves."""

    def test_write_then_read_in_order(self):
        events = trace(*READY,
                       "W 10 1 1 aa 0 1", "R 12 1 0 1 0 0 00",
                       "W 20 1 1 bb 0 1", "R 22 1 0 1 0 0 00",
                       "W 30 1 0 cc 0 0", "R 32 1 1 0 1 0 00",
                       "W 40 1 0 cc 0 0", "R 42 1 1 0 1 1 aa",
                       "R 52 1 0 1 0 1 bb", "R 62 1 0 1 0 0 bb")
        self.assertEqual(failed(events), [])

    def test_wrong_order_and_hold_are_failures(self):
        base = (*READY, "W 10 1 1 aa 0 1", "W 20 1 1 bb 0 1",
                "R 30 1 0 0 0 0 00", "R 40 1 1 0 1 0 00", "R 50 1 1 0 1 1 aa")
        self.assertEqual(failed(trace(*base, "R 60 1 0 1 0 1 bb", "R 70 1 0 1 0 0 bb")), [])
        self.assertEqual(failed(trace(*base, "R 60 1 0 1 0 1 aa")), ["response_order"])
        self.assertEqual(failed(trace(*base, "R 60 1 0 1 0 1 bb", "R 70 1 0 1 0 0 cc")),
                         ["response_hold"])

    def test_same_tick_read_does_not_see_same_tick_write(self):
        # A read accepted on the same tick as the first write uses the pre state: underflow.
        events = trace(*READY, "W 10 1 1 aa 0 1", "R 10 1 1 0 1 0 00")
        self.assertIn("underflow", failed(events))

    def test_full_is_judged_by_window_not_exact_cycle(self):
        writes = ["W %d 1 1 %02x 0 1" % (10 * (i + 1), i) for i in range(oracle.DEPTH)]
        full_lines = ["W %d 1 1 ff 1 0" % (10 * (oracle.DEPTH + 1 + i)) for i in range(4)]
        self.assertEqual(failed(trace(*READY, *writes, *full_lines)), [])
        # Full not raised with DEPTH entries and no read: safety failure and overflow.
        late = trace(*READY, *writes, "W %d 1 1 ff 0 1" % (10 * (oracle.DEPTH + 1)))
        self.assertEqual(failed(late), ["full_safety", "overflow"])
        # A read long ago: full may still be up inside the window, not after it.
        read = "R 95 1 1 0 1 0 00"
        inside = trace(*READY, *writes, read, "W 100 1 0 ff 1 0", "W 110 1 0 ff 1 0")
        self.assertEqual(failed(inside), [])
        beyond = trace(*READY, *writes, read, "W 100 1 0 ff 1 0", "W 110 1 0 ff 1 0",
                       "W 120 1 0 ff 1 0", "W 130 1 0 ff 1 0")
        self.assertEqual(failed(beyond), ["full_release_window"])

    def test_local_acceptance_and_reset(self):
        self.assertEqual(failed(trace("A 0 0", "W 10 0 1 aa 0 1")), ["local_accept_write"])
        self.assertIn("local_accept_read", failed(trace(*READY, "R 10 1 1 0 0 0 00")))
        # A reset discards the data: the read after it must not return the old word.
        events = trace(*READY, "W 10 1 1 aa 0 1", "A 15 0", "A 25 1",
                       "R 30 1 1 0 1 0 00", "R 40 1 0 1 0 1 aa")
        self.assertIn("underflow", failed(events))


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class OracleAgainstRtlTest(unittest.TestCase):
    """The real bench entry: normal control first, then RTL faults, in separate logs."""

    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp(prefix="sael-af-oracle-out-"))
        cls.code = oracle.main(["--out", str(cls.out)])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def records(self, name):
        return [json.loads(line) for line in (self.out / name).read_text(encoding="utf8").splitlines()]

    def test_normal_control_passes_and_covers_the_checkpoints(self):
        self.assertEqual(self.code, 0)
        head, *cases = self.records("normal.jsonl")
        self.assertEqual(head["kind"], "normal_control")
        self.assertEqual(len(cases), 2 * len(oracle.SCENARIOS))
        self.assertTrue(all(c["status"] == "pass" for c in cases),
                        [(c["failures"][:3], c["svaFailures"]) for c in cases])
        facts = {c["caseId"]: c["facts"] for c in cases}
        total = {k: sum(f["checkpoints"][k] for f in facts.values()) for k in oracle.CHECKPOINT_REFS}
        self.assertTrue(all(total.values()), total)
        self.assertGreater(facts["fw-s1"]["full_edges"], 0)       # VP-AF-01
        self.assertGreater(facts["fr-s1"]["empty_edges"], 0)      # VP-AF-02
        self.assertGreater(facts["ratio-s1"]["writes"], 4 * oracle.DEPTH)  # pointers wrap
        self.assertEqual(facts["rstop-s1"]["max_occupancy"], oracle.DEPTH)  # VP-AF-04
        self.assertGreater(facts["reset-s1"]["resets"], 2)        # VP-AF-06
        self.assertGreater(facts["reset-s1"]["env_requests_before_ready"], 0)
        self.assertGreater(facts["same-s1"]["same_tick_groups"], 100)

    def test_every_fault_is_killed_at_an_intended_checkpoint(self):
        faults = self.records("faults.jsonl")
        self.assertEqual([f["fault"] for f in faults], list(oracle.FAULTS))
        for fault in faults:
            with self.subTest(fault["fault"]):
                self.assertTrue(fault["killed"], fault)
                self.assertTrue(set(fault["detectedCheckpoints"]) & set(fault["intendedCheckpoints"]))
        sva = {f["fault"]: f["svaFailures"] for f in faults}
        self.assertIn("a_write_local", sva["write accepted before ready"])
        self.assertIn("a_valid_follows", sva["valid stays set"])
        self.assertEqual(sva["read from next address"], [])  # only the oracle's order check sees it
        # Normal and fault results stay in separate logs.
        self.assertNotIn('"record": "fault"', (self.out / "normal.jsonl").read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
