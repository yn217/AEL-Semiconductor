"""L2 MSHR independent oracle (REM-049): spec-derived model, scenarios MS-01..06, mutants.

The model is written from examples/l2_mshr/specs/l2_mshr.md only (line -> entry map,
waiter FIFO, sent flag, pre-edge decisions). It does not read or copy the RTL. It
checks the allocate / merge / refill / free decisions as separate conditions and
shows that each mutation candidate of ip-oracle-scenarios.json is caught by a
directed scenario. Running the RTL against it is not done here.
"""
import json
import random
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
N, WAITERS = 4, 2
FREE, WAIT, RESPOND = "FREE", "WAIT_REFILL", "RESPOND"
MUTANTS = ("overallocate", "merge_requires_free", "duplicate_line", "lost_merge",
           "same_edge_reuse", "respond_merge")


class Oracle:
    def __init__(self, mutant=None):
        self.mutant = mutant
        self.entries = [dict(state=FREE, line=None, waiters=[], sent=False) for _ in range(N)]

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


SCENARIOS = (scenario_ms01, scenario_ms02, scenario_ms03, scenario_ms04, scenario_ms05,
             scenario_ms06, scenario_ms06_pending)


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


if __name__ == "__main__":
    unittest.main()
