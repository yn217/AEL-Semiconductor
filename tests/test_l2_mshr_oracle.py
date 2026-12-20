"""Independent L2 MSHR oracle (L35, REM-049): oracle rules and RTL fault controls."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import l2_mshr_oracle as oracle

QUIET = dict(rst=1, req_valid=0, req_ready=1, req_id="0", req_addr="00000000", mem_valid=0, mem_ready=0,
             mem_entry=0, mem_line="0000000", mem_bank=0, refill_valid=0, refill_ready=1, refill_entry=0,
             refill_data="0", refill_violation=0, resp_valid=0, resp_ready=0, resp_id="0", resp_data="0")


def addr(line):
    return "%08x" % (line << 6)


def req(line, rid, ready=1):
    return dict(req_valid=1, req_ready=ready, req_id=rid, req_addr=addr(line))


def cmd(line, entry, ready=1):
    return dict(mem_valid=1, mem_ready=ready, mem_entry=entry, mem_line="%07x" % line, mem_bank=line & 1)


def refill(entry, data, flag=0):
    return dict(refill_valid=1, refill_entry=entry, refill_data=data, refill_violation=flag)


def resp(rid, data, ready=1):
    return dict(resp_valid=1, resp_ready=ready, resp_id=rid, resp_data=data)


def judged(*rows, drained=False):
    text = "\n".join("E %d " % i + " ".join(str(dict(QUIET, **r)[f]) for f in oracle.FIELDS[1:])
                     for i, r in enumerate(rows))
    failures, _ = oracle.judge("unit", oracle.parse(text))
    return sorted({f["checkpointId"] for f in failures if drained or f["checkpointId"] != "drained"})


class OracleRuleTest(unittest.TestCase):
    """Hand-written port traces, no simulator: the rules themselves."""

    def test_allocate_merge_refill_respond_in_order(self):
        rows = [req(0x100, "1"), cmd(0x100, 2), req(0x100, "2"), refill(2, "aa"),
                resp("1", "aa"), resp("2", "aa")]
        self.assertEqual(judged(*rows, drained=True), [])

    def test_condition_table(self):
        four = [req(0x100 + k, str(k)) for k in range(4)]
        self.assertEqual(judged(*four, req(0x110, "9", ready=0)), [])          # full: stall
        self.assertEqual(judged(*four, req(0x110, "9", ready=1)), ["condition_table"])
        self.assertEqual(judged(*four, req(0x100, "9", ready=1)), [])          # merge needs no FREE
        full_waiters = [req(0x100, "1"), req(0x100, "2")]
        self.assertEqual(judged(*full_waiters, req(0x100, "3", ready=0)), [])
        self.assertEqual(judged(*full_waiters, req(0x100, "3", ready=1)), ["condition_table"])
        # Same bank, other line: a new entry, not a line match (VP-MSHR-04).
        self.assertEqual(judged(req(0x100, "1"), req(0x102, "2", ready=1)), [])

    def test_respond_line_stalls_and_last_response_frees_only_after_the_edge(self):
        rows = [req(0x100, "1"), cmd(0x100, 0), refill(0, "aa")]
        self.assertEqual(judged(*rows, req(0x100, "2", ready=0)), [])
        self.assertEqual(judged(*rows, req(0x100, "2", ready=1)), ["condition_table"])
        three = [req(0x101, "2"), req(0x102, "3"), req(0x103, "4")]
        # Last response and a new line request on the same edge: pre state is full.
        same_edge = dict(resp("1", "aa"), **req(0x104, "5", ready=0))
        self.assertEqual(judged(*rows, *three, same_edge), [])
        self.assertEqual(judged(*rows, *three, dict(same_edge, req_ready=1)), ["condition_table"])

    def test_merge_on_the_refill_edge_is_answered(self):
        rows = [req(0x100, "1"), cmd(0x100, 0), dict(refill(0, "aa"), **req(0x100, "2"))]
        self.assertEqual(judged(*rows, resp("1", "aa"), resp("2", "aa"), drained=True), [])
        self.assertEqual(judged(*rows, resp("1", "aa"), drained=True), ["drained"])

    def test_command_rules(self):
        self.assertEqual(judged(req(0x100, "1"), cmd(0x100, 0), cmd(0x100, 0)), ["cmd_target"])
        self.assertEqual(judged(req(0x100, "1"), req(0x101, "2"), cmd(0x100, 0, ready=0), cmd(0x101, 1)),
                         ["cmd_hold"])
        self.assertEqual(judged(req(0x100, "1"), dict(cmd(0x100, 0), mem_bank=1)), ["cmd_bank"])

    def test_refill_and_response_rules(self):
        self.assertEqual(judged(req(0x100, "1"), refill(0, "aa", flag=1)), [])  # no command yet
        self.assertEqual(judged(req(0x100, "1"), refill(0, "aa", flag=0)), ["refill_flag"])
        base = [req(0x100, "1"), cmd(0x100, 0), refill(0, "aa")]
        self.assertEqual(judged(*base, resp("1", "bb")), ["resp_target"])
        self.assertEqual(judged(*base, resp("1", "aa", ready=0), resp("7", "aa")),
                         ["resp_hold", "resp_target"])

    def test_reset_discards_lines(self):
        rows = [req(0x100, "1"), cmd(0x100, 0), dict(QUIET, rst=0, req_ready=0, refill_ready=0)]
        self.assertEqual(judged(*rows, refill(0, "aa", flag=1), drained=True), [])
        self.assertEqual(judged(*rows, refill(0, "aa"), resp("1", "aa")), ["refill_flag", "resp_target"])


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class OracleAgainstRtlTest(unittest.TestCase):
    """The real bench entry: normal control first, then RTL faults, in separate logs."""

    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp(prefix="sael-mshr-oracle-out-"))
        cls.code = oracle.main(["--out", str(cls.out)])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def records(self, name):
        return [json.loads(line) for line in (self.out / name).read_text(encoding="utf8").splitlines()]

    def test_normal_control_passes_and_covers_the_patterns(self):
        self.assertEqual(self.code, 0)
        head, *cases = self.records("normal.jsonl")
        self.assertEqual(head["kind"], "normal_control")
        self.assertEqual(len(cases), 2 * len(oracle.SCENARIOS))
        self.assertTrue(all(c["status"] == "pass" for c in cases),
                        [(c["caseId"], c["failures"][:2], c["svaFailures"]) for c in cases])
        facts = [c["facts"] for c in cases]
        total = {k: sum(f["checkpoints"][k] for f in facts) for k in oracle.CHECKPOINT_REFS}
        self.assertTrue(all(total.values()), total)
        for name in ("full_stalls", "merges", "waiter_full_stalls_with_free", "same_bank_lines",
                     "cmd_stall_with_request", "merge_on_refill_edge", "resp_stall_with_refill",
                     "free_and_request_same_edge", "respond_line_stalls", "resets_with_lines",
                     "unknown_refills"):
            self.assertGreater(sum(f[name] for f in facts), 0, name)

    def test_every_fault_is_killed_at_an_intended_checkpoint(self):
        faults = self.records("faults.jsonl")
        self.assertEqual([f["fault"] for f in faults], list(oracle.FAULTS))
        for fault in faults:
            with self.subTest(fault["fault"]):
                self.assertTrue(fault["killed"], fault)
        self.assertNotIn('"record": "fault"', (self.out / "normal.jsonl").read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
