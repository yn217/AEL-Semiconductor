"""L2 MSHR independent oracle (REM-049, OPC-AT-03) with fault controls.

Runs directed vectors through the behavioural DUT stand-in and the spec-derived oracle.
Normal control and each fault are separate logs. No RTL simulator is used here, and no
independent human review is claimed. Run: python tests/test_l2_mshr_oracle.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from l2_mshr_oracle import Oracle  # noqa: E402
from l2_mshr_dut_model import Dut  # noqa: E402


def L(n):  # address of line n
    return n << 6


def cyc(req=None, refill=None, mem_ready=1, resp_ready=1, rst_n=1):
    return {"rst_n": rst_n, "req": req, "refill": refill, "mem_ready": mem_ready,
            "resp_ready": resp_ready}


IDLE = cyc()
VECTORS = {
    # VP-MSHR-01/04: 4 distinct lines (lines 0 and 2 share a bank), 5th stalls
    "capacity_and_same_bank": [cyc((1, L(0))), cyc((2, L(2))), cyc((3, L(1))), cyc((4, L(3))),
                               cyc((5, L(4))), IDLE, IDLE, IDLE],
    # VP-MSHR-03: waiter exhaustion while a FREE entry exists
    "waiter_exhaustion": [cyc((1, L(0))), cyc((2, L(0))), cyc((3, L(0))), cyc((4, L(0))),
                          IDLE, IDLE],
    # VP-MSHR-02: merge while all entries are in use
    "merge_when_full": [cyc((1, L(0))), cyc((2, L(1))), cyc((3, L(2))), cyc((4, L(3))),
                        cyc((5, L(1))), IDLE, IDLE, IDLE, IDLE],
    # VP-MSHR-06/07/09/08: merge on refill edge, response stall, RESPOND re-request,
    # last response with a new request on the same edge
    "refill_response_paths": [cyc((1, L(0))), IDLE, cyc((2, L(0)), refill=L(0)),
                              cyc(resp_ready=0), cyc((9, L(0)), resp_ready=0),
                              cyc((3, L(1))), cyc(resp_ready=0), cyc(), cyc((7, L(0))), IDLE,
                              IDLE, IDLE, IDLE],
    # VP-MSHR-09 with spare waiter room: RESPOND line must still stall
    "respond_rerequest": [cyc((1, L(0))), IDLE, cyc(refill=L(0), resp_ready=0),
                          cyc((9, L(0)), resp_ready=0), cyc(resp_ready=0), cyc(), IDLE, IDLE],
    # VP-MSHR-05/10 and refill to a line without entry / before its command
    "command_and_unknown_refill": [cyc((1, L(0)), mem_ready=0), cyc(mem_ready=0), cyc(),
                                   cyc(refill=L(5)), cyc(refill=L(0)), IDLE, IDLE, IDLE,
                                   cyc(rst_n=0), cyc((6, L(0))), IDLE, IDLE],
    # a second entry that must not be freed by early release (response ledger)
    "two_lines_free_order": [cyc((1, L(0))), cyc((2, L(1))), IDLE, IDLE, cyc(refill=L(1)),
                             cyc(refill=L(0)), IDLE, IDLE, IDLE, IDLE, IDLE],
}

FAULTS = {
    "bank_match": "bank taken as line match",
    "merge_respond": "merge into RESPOND entry",
    "waiter_full_alloc": "waiter exhaustion allocates a duplicate entry",
    "merge_lost": "merge lost on the refill edge",
    "resend": "memory command sent again",
    "violation_unflagged": "unknown refill not flagged",
    "early_free": "entry freed before the last waiter responded (wrong release)",
    "wrong_id": "response ID of the wrong waiter",
}


def run(fault=None):
    dut, oracle, log = Dut(fault), Oracle(), []
    for name, vec in VECTORS.items():
        dut.__init__(fault)
        oracle.reset()
        for i, ev in enumerate(vec):
            obs = dut.step(ev)
            oracle.step((name, i), dict(ev, **obs))
    log = oracle.results
    return log


class L2MshrOracleTest(unittest.TestCase):
    def test_normal_control_passes_and_covers_checkpoints(self):
        log = run()
        self.assertEqual([r for r in log if r["status"] == "fail"], [])
        seen = {r["checkpoint"] for r in log}
        self.assertEqual(seen, {"req_ready", "mem_cmd_once", "resp_fifo", "refill_violation"})
        self.assertTrue(any(r["environmentViolation"] for r in log))
        for ev_name in ("capacity_and_same_bank", "waiter_exhaustion", "respond_rerequest"):
            self.assertTrue(any(r["cycle"][0] == ev_name and r["checkpoint"] == "req_ready"
                                and r["expected"] is False for r in log), ev_name)

    def test_faults_are_killed(self):
        for fault, text in FAULTS.items():
            with self.subTest(fault):
                fails = [r for r in run(fault) if r["status"] == "fail"]
                self.assertTrue(fails, text)

    def test_oracle_rejects_dut_accepting_what_spec_forbids(self):
        o = Oracle()
        o.step(0, {"rst_n": 1, "req": (1, L(0)), "req_ready": True})
        o.step(1, {"rst_n": 1, "req": (2, L(0)), "req_ready": True})
        o.step(2, {"rst_n": 1, "req": (3, L(0)), "req_ready": True})  # waiters full
        self.assertEqual(len(o.failures()), 1)
        # the false accept must not be absorbed into expected state
        self.assertEqual(o.entries[0]["waiters"], [1, 2])


if __name__ == "__main__":
    unittest.main()
