"""L2 MSHR independent oracle (REM-049): spec-derived model, scenarios MS-01..07, mutants.

Part 2 (OPC-AT-03) also runs directed vectors through the behavioural DUT stand-in
(tests/reference/l2_mshr_dut_model.py) and the checkpoint oracle (tests/reference/l2_mshr_oracle.py) with
fault controls. No RTL simulator is used, and no independent human review is claimed.

The model is written from examples/l2_mshr/specs/l2_mshr.md only (line -> entry map,
waiter FIFO, sent flag, pre-edge decisions). It does not read or copy the RTL. It
checks the allocate / merge / refill / free decisions as separate conditions and
shows that each mutation candidate of ip-oracle-scenarios.json is caught by a
directed scenario. Running the RTL against it is not done here.
"""
import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reference"))
from l2_mshr_oracle import Oracle as DutOracle  # noqa: E402
from l2_mshr_dut_model import Dut  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
N, WAITERS = 4, 2
FREE, WAIT, RESPOND = "FREE", "WAIT_REFILL", "RESPOND"
MUTANTS = ("overallocate", "merge_requires_free", "duplicate_line", "lost_merge",
           "same_edge_reuse", "respond_merge", "stall_switch")


class Oracle:
    def __init__(self, mutant=None):
        self.mutant = mutant
        self.entries = [dict(state=FREE, line=None, waiters=[], sent=False) for _ in range(N)]
        self.rr = 0
        self.cur = None

    def command(self):
        """Entry offered for a memory command: held while pending, else round-robin after the last accept."""
        cands = [i for i, e in enumerate(self.entries) if e["state"] == WAIT and not e["sent"]]
        if not cands:
            self.cur = None
        elif self.mutant == "stall_switch":
            self.cur = cands[0]
        elif self.cur not in cands:
            self.cur = min(cands, key=lambda i: (i - self.rr) % N)
        return self.cur

    def find(self, line):
        for i, e in enumerate(self.entries):
            if e["state"] != FREE and e["line"] == line:
                return i
        return None

    def request_decision(self, line):
        """Pre-state decision: ('alloc', i) / ('merge', i) / ('stall', None)."""
        m = self.mutant
        hit = self.find(line)
        free = [i for i, e in enumerate(self.entries) if e["state"] == FREE]
        if hit is None or m == "duplicate_line" and len(self.entries[hit]["waiters"]) >= WAITERS:
            if free:
                return "alloc", free[0]
            return ("alloc", 0) if m == "overallocate" else ("stall", None)
        e = self.entries[hit]
        if e["state"] == WAIT:
            if m == "merge_requires_free" and not free:
                return "stall", None
            return ("merge", hit) if len(e["waiters"]) < WAITERS else ("stall", None)
        if m == "respond_merge" and len(e["waiters"]) < WAITERS:
            return "merge", hit
        return "stall", None

    def step(self, req=None, mem_accept=None, refill=None, resp_accept=None):
        """One edge. req=(line,id); mem_accept/refill/resp_accept=entry index.
        Returns (decision, post list of (state, line, waiters))."""
        decision = self.request_decision(req[0]) if req else ("none", None)
        if self.mutant == "same_edge_reuse" and req and decision[0] == "stall" and resp_accept is not None:
            e = self.entries[resp_accept]
            if e["state"] == RESPOND and len(e["waiters"]) == 1 and self.find(req[0]) is None:
                decision = ("alloc", resp_accept)
        if mem_accept is not None:
            e = self.entries[mem_accept]
            assert e["state"] == WAIT and not e["sent"], "one command per allocation"
            e["sent"] = True
            self.rr = (mem_accept + 1) % N
        if resp_accept is not None:
            e = self.entries[resp_accept]
            assert e["state"] == RESPOND
            e["waiters"].pop(0)
            if not e["waiters"]:
                e.update(state=FREE, line=None, sent=False)
        refilled = None
        if refill is not None:
            e = self.entries[refill]
            assert e["state"] == WAIT and e["sent"], "refill needs a sent WAIT_REFILL entry"
            e["state"] = RESPOND
            refilled = refill
        kind, idx = decision
        if kind == "alloc":
            self.entries[idx] = dict(state=WAIT, line=req[0], waiters=[req[1]], sent=False)
        elif kind == "merge" and not (self.mutant == "lost_merge" and refilled == idx):
            self.entries[idx]["waiters"].append(req[1])
        return decision, [(e["state"], e["line"], list(e["waiters"])) for e in self.entries]

    def reset(self):
        self.__init__(self.mutant)


def fill(o, lines, sent=True):
    for k, line in enumerate(lines):
        o.step(req=(line, k))
        if sent:
            o.step(mem_accept=k)


def scenario_ms01(o):
    fill(o, [0x10, 0x11, 0x12, 0x13])
    d, post = o.step(req=(0x14, 9))
    assert d[0] == "stall" and sum(s != FREE for s, _, _ in post) == 4, "MS-01"
    assert len({l for _, l, _ in post}) == 4


def scenario_ms02(o):
    fill(o, [0x10, 0x11, 0x12, 0x13])
    d, post = o.step(req=(0x12, 9))
    assert d == ("merge", 2) and post[2][2] == [2, 9], "MS-02"


def scenario_ms03(o):
    fill(o, [0x10], sent=True)
    o.step(req=(0x10, 1))
    d, post = o.step(req=(0x10, 2))
    assert d[0] == "stall" and sum(s != FREE for s, _, _ in post) == 1, "MS-03"


def scenario_ms04(o):
    fill(o, [0x10])
    d, post = o.step(req=(0x10, 7), refill=0)
    assert d == ("merge", 0) and post[0] == (RESPOND, 0x10, [0, 7]), "MS-04"


def scenario_ms05(o):
    fill(o, [0x10, 0x11, 0x12, 0x13])
    o.step(refill=0)
    d, post = o.step(req=(0x14, 9), resp_accept=0)
    assert d[0] == "stall" and post[0][0] == FREE, "MS-05"


def scenario_ms06(o):
    fill(o, [0x10])
    o.step(refill=0)
    d, post = o.step(req=(0x10, 9), resp_accept=0)
    assert d[0] == "stall" and post[0][0] == FREE, "MS-06"


def scenario_ms06_pending(o):
    fill(o, [0x10])
    o.step(refill=0)
    d, post = o.step(req=(0x10, 9))
    assert d[0] == "stall" and post[0] == (RESPOND, 0x10, [0]), "MS-06 pending"


def scenario_ms07(o):
    o.step(req=(0x10, 0))
    assert o.command() == 0, "MS-07 round-robin start"
    o.step(mem_accept=0)
    o.step(req=(0x11, 1))
    assert o.command() == 1, "MS-07 round-robin after accept"
    o.step(refill=0)
    o.step(resp_accept=0)
    o.step(req=(0x12, 2))
    assert o.command() == 1 and o.entries[1]["line"] == 0x11, "MS-07 pending selection held"


SCENARIOS = (scenario_ms01, scenario_ms02, scenario_ms03, scenario_ms04, scenario_ms05,
             scenario_ms06, scenario_ms06_pending, scenario_ms07)


def passes(mutant, scenario):
    try:
        scenario(Oracle(mutant))
        return True
    except AssertionError:
        return False


class L2MshrOracleTest(unittest.TestCase):
    def test_reference_passes_every_scenario(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario.__name__):
                scenario(Oracle())

    def test_each_mutation_candidate_is_caught(self):
        for mutant in MUTANTS:
            with self.subTest(mutant):
                self.assertTrue(any(not passes(mutant, s) for s in SCENARIOS), mutant)

    def test_candidates_match_contract(self):
        data = json.loads((ROOT / "tests/contracts/ip-oracle-scenarios.json").read_text(encoding="utf8"))
        scenarios = [s for s in data["cases"] if s["ip"] == "l2_mshr"]
        found = {s["mutationCandidate"] for s in scenarios}
        self.assertTrue(set(MUTANTS) <= found, found)

    def test_condition_table_separately(self):
        # rows of spec section 4, built from explicit pre-states
        for same, state, waiters, free, expect in (
                (False, None, 0, True, "alloc"), (False, None, 0, False, "stall"),
                (True, WAIT, 1, True, "merge"), (True, WAIT, 1, False, "merge"),
                (True, WAIT, 2, True, "stall"), (True, WAIT, 2, False, "stall"),
                (True, RESPOND, 1, True, "stall"), (True, RESPOND, 1, False, "stall")):
            with self.subTest((same, state, waiters, free)):
                o = Oracle()
                used = N - (1 if free else 0) - (1 if same else 0)
                for i in range(used):
                    o.entries[i] = dict(state=WAIT, line=0x20 + i, waiters=[i], sent=True)
                if same:
                    o.entries[used] = dict(state=state, line=0x10, waiters=list(range(waiters)), sent=True)
                self.assertEqual(o.request_decision(0x10)[0], expect)

    def test_random_invariants(self):
        rng = random.Random(93)
        o = Oracle()
        next_id = 0
        for _ in range(5000):
            line = 0x10 + rng.randrange(6)
            decision = o.request_decision(line)
            mem = [i for i, e in enumerate(o.entries) if e["state"] == WAIT and not e["sent"]]
            ref = [i for i, e in enumerate(o.entries) if e["state"] == WAIT and e["sent"]]
            rsp = [i for i, e in enumerate(o.entries) if e["state"] == RESPOND]
            o.step(req=(line, next_id) if rng.random() < .7 else None,
                   mem_accept=rng.choice(mem) if mem and rng.random() < .5 else None,
                   refill=rng.choice(ref) if ref and rng.random() < .5 else None,
                   resp_accept=rng.choice(rsp) if rsp and rng.random() < .5 else None)
            next_id += 1
            lines = [e["line"] for e in o.entries if e["state"] != FREE]
            self.assertEqual(len(lines), len(set(lines)))
            for e in o.entries:
                self.assertLessEqual(len(e["waiters"]), WAITERS)
                self.assertEqual(e["state"] == FREE, not e["waiters"])
            self.assertIn(decision[0], ("alloc", "merge", "stall"))


# Part 2 (OPC-AT-03): directed vectors through the behavioural DUT stand-in and the
# checkpoint oracle of tests/l2_mshr_oracle.py, with fault controls.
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
    dut, oracle, log = Dut(fault), DutOracle(), []
    for name, vec in VECTORS.items():
        dut.__init__(fault)
        oracle.reset()
        for i, ev in enumerate(vec):
            obs = dut.step(ev)
            oracle.step((name, i), dict(ev, **obs))
    log = oracle.results
    return log


def format_log(label, log):
    lines = [f"# {label}"]
    for r in log:
        lines.append(json.dumps(r, sort_keys=True, ensure_ascii=False))
    lines.append(f"# total={len(log)} fail={sum(r['status'] == 'fail' for r in log)}")
    return "\n".join(lines) + "\n"


def write_control_logs(out_dir):
    """Run the normal control and every fault control; save them as separate files."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    normal = out / "normal_control.log"
    fault = out / "fault_control.log"
    normal.write_text(format_log("normal control", run()), encoding="utf8")
    parts = [format_log(f"fault control: {name} ({text})", run(name)) for name, text in FAULTS.items()]
    fault.write_text("".join(parts), encoding="utf8")
    return normal, fault


class L2MshrControlLogTest(unittest.TestCase):
    def test_normal_and_fault_logs_are_separate_files(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            normal, fault = write_control_logs(d)
            self.assertNotEqual(normal, fault)
            n_text = normal.read_text(encoding="utf8")
            f_text = fault.read_text(encoding="utf8")
            self.assertIn("fail=0", n_text)
            self.assertNotIn('"status": "fail"', n_text)
            self.assertNotIn("fault control", n_text)
            self.assertNotIn("normal control", f_text)
            for name in FAULTS:
                self.assertIn(f"fault control: {name} ", f_text)
            self.assertIn('"status": "fail"', f_text)

    def test_every_fault_section_records_a_failure(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            _, fault = write_control_logs(d)
            sections = fault.read_text(encoding="utf8").split("# fault control: ")[1:]
            self.assertEqual(len(sections), len(FAULTS))
            for sec in sections:
                self.assertNotIn("fail=0\n", sec.splitlines()[-1] + "\n", sec.splitlines()[0])


class L2MshrDutOracleTest(unittest.TestCase):
    def test_normal_control_passes_and_covers_checkpoints(self):
        log = run()
        self.assertEqual([r for r in log if r["status"] == "fail"], [])
        seen = {r["checkpointId"] for r in log}
        self.assertEqual(seen, {"req_ready", "mem_cmd_once", "resp_fifo", "refill_violation"})
        self.assertTrue(any(r["environmentViolation"] for r in log))
        for ev_name in ("capacity_and_same_bank", "waiter_exhaustion", "respond_rerequest"):
            self.assertTrue(any(r["cycle"][0] == ev_name and r["checkpointId"] == "req_ready"
                                and r["expected"] is False for r in log), ev_name)

    def test_faults_are_killed(self):
        for fault, text in FAULTS.items():
            with self.subTest(fault):
                fails = [r for r in run(fault) if r["status"] == "fail"]
                self.assertTrue(fails, text)

    def test_oracle_rejects_dut_accepting_what_spec_forbids(self):
        o = DutOracle()
        o.step(0, {"rst_n": 1, "req": (1, L(0)), "req_ready": True})
        o.step(1, {"rst_n": 1, "req": (2, L(0)), "req_ready": True})
        o.step(2, {"rst_n": 1, "req": (3, L(0)), "req_ready": True})  # waiters full
        self.assertEqual(len(o.failures()), 1)
        # the false accept must not be absorbed into expected state
        self.assertEqual(o.entries[0]["waiters"], [1, 2])


if __name__ == "__main__":
    unittest.main()
