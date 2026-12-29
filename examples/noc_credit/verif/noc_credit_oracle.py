"""Independent oracle for the NoC credit / packet lock evaluation circuit (REM-050, spec noc_credit.md).

The oracle only reads the external handshake trace (per-edge, pre-edge samples) and keeps its own
per-VC credit ledger, per-source flit queues, packet owner and round-robin pointer, derived from
REQ-NOC-001..006. It does not import or read the RTL. `ReferenceModel` is a Python stand-in used to
produce traces with injectable faults; it is NOT the RTL, so passing it says nothing about the RTL.

Trace record (one dict per clock edge, values before the edge):
  rst_n, in_valid[2], in_ready[2], in_vc[2], in_type[2], in_data[2],
  out_valid, out_ready, out_vc, out_type, out_data, credit_return[2], credit_violation[2]
Flit type: 0 head, 1 body, 2 tail, 3 single. Source s = 2 * input + vc. Payloads must be unique.
"""
import random

HEAD, BODY, TAIL, SINGLE = 0, 1, 2, 3
UNKNOWN = -1


class Oracle:
    def __init__(self, credits=4, depth=4):
        self.C, self.depth = credits, depth
        self.reset()
        self.errors = []
        self.env_violations = []
        self.packet_env_violations = []
        self.unknown = []
        self.cycle = 0
        self.accepted = 0

    def reset(self):
        self.credit = [self.C, self.C]
        self.halted = [False, False]
        self.queue = [[] for _ in range(4)]
        self.owner = None
        self.pend = None
        self.stall = None
        self.rr = 0
        self.input_packet_open = [False] * 4
        self.packet_blocked = False

    def fail(self, rule, text):
        self.errors.append((self.cycle, rule, text))

    def _expected_pick(self):
        for k in range(4):
            s = (self.rr + k) % 4
            q = self.queue[s]
            if q and q[0][1] in (HEAD, SINGLE):
                if self.halted[s % 2]:
                    return UNKNOWN
                if self.credit[s % 2] > 0:
                    return s
        return None

    def step(self, r):
        self.cycle += 1
        if not r["rst_n"]:
            # Reset is synchronous, but these interface signals are gated by rst_n.
            if r["out_valid"] or any(r["in_ready"]) or any(r["credit_violation"]):
                self.fail("REQ-NOC-001", "reset must suppress transfer and violation outputs")
            self.reset()
            return
        # Recovery from malformed input packets is unspecified. Resume checking
        # after a coordinated reset rather than inventing a recovery policy.
        if self.packet_blocked:
            return
        src = None
        if self.stall is not None and not (r["out_valid"] and
                                           (r["out_vc"], r["out_type"], r["out_data"]) == self.stall):
            self.fail("REQ-NOC-003/006", "output not held while stalled")
        if r["out_valid"]:
            flit = (r["out_vc"], r["out_type"], r["out_data"])
            matches = [s for s in range(4) if s % 2 == r["out_vc"] and self.queue[s]
                       and self.queue[s][0] == flit]
            if len(matches) != 1:
                self.fail("REQ-NOC-006", "output flit is not the head of exactly one source FIFO")
            else:
                src = matches[0]
                if self.halted[r["out_vc"]]:
                    self.unknown.append((self.cycle, r["out_vc"]))
                elif self.credit[r["out_vc"]] <= 0:
                    self.fail("REQ-NOC-002", "send offered without pre-edge credit")
                if self.owner is not None:
                    if src != self.owner:
                        self.fail("REQ-NOC-004", "flit from a non-owner source while a packet is locked")
                    if r["out_type"] not in (BODY, TAIL):
                        self.fail("REQ-NOC-004", "head/single inside a locked packet")
                else:
                    if r["out_type"] not in (HEAD, SINGLE):
                        self.fail("REQ-NOC-003", "body/tail without an owner")
                    elif self.pend is not None:
                        if src != self.pend:
                            self.fail("REQ-NOC-003", "pending selection changed")
                    else:
                        expected = self._expected_pick()
                        if expected == UNKNOWN:
                            self.unknown.append((self.cycle, src))
                        elif src != expected:
                            self.fail("REQ-NOC-003", "not the round-robin choice among credited heads")
        accept = bool(r["out_valid"]) and bool(r["out_ready"]) and src is not None
        sent = [0, 0]
        if accept:
            self.queue[src].pop(0)
            sent[r["out_vc"]] = 1
            self.accepted += 1
            if r["out_type"] == HEAD:
                self.owner = src
            if r["out_type"] in (TAIL, SINGLE):
                self.owner = None
                self.rr = (src + 1) % 4
            self.pend = None
            self.stall = None
        elif r["out_valid"]:
            self.stall = (r["out_vc"], r["out_type"], r["out_data"])
            if self.owner is None and src is not None:
                self.pend = src
        else:
            self.stall = None
        for v in range(2):
            if self.halted[v]:
                self.unknown.append((self.cycle, v))
                continue
            ret = 1 if r["credit_return"][v] else 0
            expected_violation = (ret and not sent[v] and self.credit[v] == self.C) or \
                                 (sent[v] and not ret and self.credit[v] == 0)
            if expected_violation:
                self.env_violations.append((self.cycle, v))
            if bool(r["credit_violation"][v]) != bool(expected_violation):
                self.fail("REQ-NOC-002", "credit_violation does not match the ledger on VC%d" % v)
            if expected_violation:
                self.halted[v] = True
            else:
                self.credit[v] += ret - sent[v]
        for i in range(2):
            if r["in_valid"][i] and r["in_ready"][i]:
                s = 2 * i + r["in_vc"][i]
                typ = r["in_type"][i]
                if (self.input_packet_open[s] and typ not in (BODY, TAIL) or
                        not self.input_packet_open[s] and typ not in (HEAD, SINGLE)):
                    self.packet_env_violations.append((self.cycle, s, typ))
                    self.packet_blocked = True
                    continue
                self.input_packet_open[s] = typ in (HEAD, BODY)
                if len(self.queue[s]) >= self.depth:
                    self.fail("REQ-NOC-006", "input accepted into a full FIFO")
                else:
                    self.queue[s].append((r["in_vc"][i], r["in_type"][i], r["in_data"][i]))


class ReferenceModel:
    """Cycle model with optional fault; used only to feed the oracle."""

    def __init__(self, fault=None, credits=4, depth=4):
        self.fault, self.C, self.depth = fault, credits, depth
        self.reset()

    def reset(self):
        self.queue = [[] for _ in range(4)]
        self.credit = [self.C, self.C]
        self.owner = None
        self.pend = None
        self.rr = 0

    def cycle(self, rst_n, in_valid, in_vc, in_type, in_data, out_ready, credit_return):
        if not rst_n:
            self.reset()
            return None
        f = self.fault
        in_ready = [int(len(self.queue[2 * i + in_vc[i]]) < self.depth) for i in range(2)]
        pick = None
        for k in range(4):
            s = (self.rr + k) % 4
            q = self.queue[s]
            if q and q[0][1] in (HEAD, SINGLE) and (f == "no_credit_gate" or self.credit[s % 2] > 0):
                pick = s
                break
        if self.owner is not None:
            src = self.owner
            q = self.queue[src]
            valid = bool(q) and (f == "owner_ignores_credit" or self.credit[src % 2] > 0)
        else:
            src = self.pend if (self.pend is not None and f != "pending_switch") else pick
            valid = src is not None
        flit = self.queue[src][0] if valid and self.queue[src] else (0, 0, 0)
        valid = valid and bool(self.queue[src])
        rec = dict(rst_n=1, in_valid=list(in_valid), in_ready=in_ready, in_vc=list(in_vc),
                   in_type=list(in_type), in_data=list(in_data), out_valid=int(valid),
                   out_ready=int(out_ready), out_vc=flit[0], out_type=flit[1], out_data=flit[2],
                   credit_return=list(credit_return))
        accept = valid and out_ready
        sent = [0, 0]
        viol = [0, 0]
        if accept:
            self.queue[src].pop(0)
            sent[flit[0]] = 1
            if flit[1] == HEAD:
                self.owner = src
            if flit[1] == TAIL or (f == "owner_leaks" and flit[1] == BODY):
                self.owner = None
            if flit[1] in (TAIL, SINGLE):
                if flit[1] == SINGLE:
                    self.owner = None
                if f != "rr_stuck":
                    self.rr = (src + 1) % 4
            self.pend = None
        elif valid and self.owner is None:
            self.pend = src
        if f == "release_on_tail_valid" and valid and flit[1] == TAIL and not accept:
            self.owner = None
        for v in range(2):
            rv = credit_return[v]
            if f == "return_vc_swap":
                rv = credit_return[1 - v]
            if rv and not sent[v] and self.credit[v] == self.C:
                viol[v] = 1
            elif sent[v] and not rv and self.credit[v] == 0:
                viol[v] = 1
            else:
                self.credit[v] += int(bool(rv)) - sent[v]
        if f == "no_violation_flag":
            viol = [0, 0]
        for i in range(2):
            if in_valid[i] and in_ready[i]:
                self.queue[2 * i + in_vc[i]].append((in_vc[i], in_type[i], in_data[i]))
        rec["credit_violation"] = viol
        return rec


def random_trace(seed, cycles=600, fault=None, ret_prob=0.4, ready_prob=0.6, resets=()):
    """Environment honouring the contract: VC-ordered packets, returns only for sent flits."""
    rnd = random.Random(seed)
    model = ReferenceModel(fault)
    counter = [0]
    plan = [[[] for _ in range(2)] for _ in range(2)]
    outstanding = [0, 0]
    pending = [None, None]
    trace = []

    def next_flit(i, v):
        if not plan[i][v]:
            n = rnd.choice((1, 1, 2, 3, 5))
            kinds = [SINGLE] if n == 1 else [HEAD] + [BODY] * (n - 2) + [TAIL]
            plan[i][v] = kinds
        counter[0] += 1
        return (v, plan[i][v].pop(0), counter[0])

    for t in range(cycles):
        rst_n = 0 if t in resets or t < 2 else 1
        if not rst_n:
            plan[:] = [[[] for _ in range(2)] for _ in range(2)]
            pending[:] = [None, None]
            outstanding[:] = [0, 0]
        in_valid, in_vc, in_type, in_data = [0, 0], [0, 0], [0, 0], [0, 0]
        for i in range(2):
            if rst_n and pending[i] is None and rnd.random() < 0.7:
                pending[i] = next_flit(i, rnd.randrange(2))
            if rst_n and pending[i] is not None:
                in_valid[i] = 1
                in_vc[i], in_type[i], in_data[i] = pending[i]
        rets = [int(outstanding[v] > 0 and rnd.random() < ret_prob) for v in range(2)]
        rec = model.cycle(rst_n, in_valid, in_vc, in_type, in_data, int(rnd.random() < ready_prob), rets)
        if rec is None:
            trace.append(dict(rst_n=0, in_valid=[0, 0], in_ready=[0, 0], in_vc=[0, 0], in_type=[0, 0],
                              in_data=[0, 0], out_valid=0, out_ready=0, out_vc=0, out_type=0, out_data=0,
                              credit_return=[0, 0], credit_violation=[0, 0]))
            continue
        trace.append(rec)
        for i in range(2):
            if rec["in_valid"][i] and rec["in_ready"][i]:
                pending[i] = None
        for v in range(2):
            outstanding[v] -= rets[v] and 1
        if rec["out_valid"] and rec["out_ready"]:
            outstanding[rec["out_vc"]] += 1
    return trace


def check(trace, credits=4, depth=4):
    oracle = Oracle(credits, depth)
    for rec in trace:
        oracle.step(rec)
    return oracle
