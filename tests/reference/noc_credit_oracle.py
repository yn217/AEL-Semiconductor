"""Independent NoC credit / packet-lock oracle (REM-050, OPC-AT-04).

Derived only from examples/noc_credit/specs/noc_credit.md (REQ-NOC-001..006,
section 4 table). It does not read or copy the RTL. It checks an observed
per-edge trace; the expected values below were written by hand from the spec,
not produced by any DUT. Source s = 2*input + VC (index order is the
round-robin order assumed here; the spec does not fix the order).

Edge event: rst_n, ret=[r0,r1], accept=None|{src,type} (type 0 head, 1 body,
2 tail, 3 single), offered=[srcs eligible before the edge], and the observed
post-edge credit/violation flags. Status is pass/fail/unknown; an environment
violation is a separate axis. A VC halted by an environment violation reports
unknown until reset.
"""
from pathlib import Path
import hashlib
import json
import sys

C = 4
HEAD, BODY, TAIL, SINGLE = 0, 1, 2, 3
PROFILE_ID = "noc-credit-gold-v1"
SPEC = Path(__file__).resolve().parents[2] / "examples/noc_credit/specs/noc_credit.md"
SOURCE_DIGEST = hashlib.sha256(SPEC.read_bytes()).hexdigest()
STATUSES = ("pass", "fail", "unknown", "not_run")


class Gold:
    def __init__(self):
        self.credit = [C, C]
        self.owner = None
        self.rr = 0

    def step(self, ev, idx):
        """Return (results, env_violations). results: dicts per checkpoint."""
        out, env = [], []
        if not ev["rst_n"]:
            self.credit, self.owner, self.rr = [C, C], None, 0
            out.append(_rec("reset_accept", "pass" if ev.get("accept") is None else "fail",
                            None, ev.get("accept"), "no transfer on a reset edge"))
            out.append(_rec("reset_credit", _eq(ev["post_credit"], [C, C]), [C, C], ev["post_credit"],
                            "credit=C after reset"))
            out.append(_rec("reset_flags", _eq(ev["post_violation"], [0, 0]), [0, 0], ev["post_violation"],
                            "no violation"))
            return out, env
        acc = ev.get("accept")
        pre = list(self.credit)
        halted = [pre[v] is None for v in range(2)]
        sent = [0, 0]
        if acc is not None:
            src, typ = acc["src"], acc["type"]
            sent[src % 2] = 1
            if halted[src % 2]:
                out.append(_rec("send_credit", "unknown", "pre credit > 0", None,
                                "source VC halted by environment violation"))
            else:
                out.append(_rec("send_credit", "pass" if pre[src % 2] > 0 else "fail",
                                "pre credit > 0", pre[src % 2],
                                "send needs pre credit > 0 (same-edge return does not count)"))
            if self.owner is None:
                ok = typ in (HEAD, SINGLE)
                out.append(_rec("owner_start", "pass" if ok else "fail", "head or single", typ,
                                "only head/single starts a packet"))
                offered = ev.get("offered", [])
                if offered:
                    first = min(offered, key=lambda s: (s - self.rr) % 4)
                    out.append(_rec("round_robin", "pass" if src == first else "fail", first, src,
                                    "round-robin choice among credited heads, rr=%d" % self.rr))
                if typ == HEAD:
                    self.owner = src
                elif typ == SINGLE:
                    self.rr = (src + 1) % 4
            else:
                ok = src == self.owner and typ in (BODY, TAIL)
                out.append(_rec("owner_lock", "pass" if ok else "fail",
                                "owner=%d body/tail" % self.owner, "src=%d type=%d" % (src, typ),
                                "only owner body/tail while locked"))
                if typ == TAIL and src == self.owner:
                    self.owner = None
                    self.rr = (src + 1) % 4
        for v in range(2):
            r = ev["ret"][v]
            if halted[v]:
                out.append(_rec("credit_post_vc%d" % v, "unknown", None, ev["post_credit"][v],
                                "VC state unknown after violation; reset required"))
                out.append(_rec("violation_vc%d" % v, "unknown", None, ev["post_violation"][v],
                                "VC state unknown after violation"))
                continue
            if sent[v] and pre[v] == 0:
                # The illegal transfer already failed send_credit. Its subsequent
                # state is outside the contract; never propagate negative credit.
                self.credit[v] = None
                out.append(_rec("credit_post_vc%d" % v, "unknown", None, ev["post_credit"][v],
                                "illegal send at zero credit; subsequent state undefined"))
                out.append(_rec("violation_vc%d" % v, "unknown", None, ev["post_violation"][v],
                                "illegal send at zero credit"))
                continue
            if sent[v] == 0 and r == 1 and pre[v] == C:
                env.append((idx, "return at full credit on VC%d" % v))
                self.credit[v] = None
                out.append(_rec("credit_post_vc%d" % v, "unknown", None, ev["post_credit"][v],
                                "recovery undefined (spec TBD)"))
                out.append(_rec("violation_vc%d" % v, "pass" if ev["post_violation"][v] == 1 else "fail",
                                1, ev["post_violation"][v], "violation recorded"))
                continue
            post = pre[v] - sent[v] + r
            self.credit[v] = post
            out.append(_rec("credit_post_vc%d" % v, "pass" if ev["post_credit"][v] == post else "fail",
                            post, ev["post_credit"][v], "post=pre-sent+returned"))
            out.append(_rec("violation_vc%d" % v, "pass" if ev["post_violation"][v] == 0 else "fail",
                            0, ev["post_violation"][v], "no violation"))
        return out, env


def _rec(checkpoint, status, expected, actual, reason):
    return dict(checkpointId=checkpoint, status=status, expected=expected, actual=actual, reason=reason)


def _eq(a, b):
    return "pass" if list(a) == list(b) else "fail"


def run(case):
    gold, results, env = Gold(), [], []
    for i, ev in enumerate(case["events"]):
        res, e = gold.step(ev, i)
        for r in res:
            results.append(dict(r, caseId=case["id"], eventRef="%s#%d" % (case["id"], i),
                                requirementRefs=list(case["reqs"]), sourceDigest=SOURCE_DIGEST,
                                profileId=PROFILE_ID))
        env += e
    return results, env


def edge(post, ret=(0, 0), accept=None, offered=(), viol=(0, 0), rst_n=1):
    return dict(rst_n=rst_n, ret=list(ret), accept=accept, offered=list(offered),
                post_credit=list(post), post_violation=list(viol))


def acc(src, typ):
    return dict(src=src, type=typ)


def _exhaust():
    ev = [edge([C, C], rst_n=0)]
    for k in range(1, C + 1):
        ev.append(edge([C - k, C], accept=acc(0, SINGLE), offered=[0]))
    return ev


# Hand-written from the spec; one case per minimum pattern the checker can see.
CASES = [
    dict(id="VP-NOC-01", reqs=["REQ-NOC-001"], events=[edge([C, C], rst_n=0)]),
    dict(id="VP-NOC-02", reqs=["REQ-NOC-002"], events=_exhaust()),
    dict(id="VP-NOC-03", reqs=["REQ-NOC-002"], events=_exhaust() + [
        edge([1, C], ret=[1, 0]),
        edge([0, C], accept=acc(0, SINGLE), offered=[0])]),
    dict(id="VP-NOC-04", reqs=["REQ-NOC-002"], events=[
        edge([C, C], rst_n=0), edge([C - 1, C], accept=acc(0, SINGLE), offered=[0]),
        edge([C - 1, C], accept=acc(0, SINGLE), offered=[0], ret=[1, 0])]),
    dict(id="VP-NOC-05", reqs=["REQ-NOC-002"], events=[
        edge([C, C], rst_n=0), edge([C, C - 1], accept=acc(1, SINGLE), offered=[1]),
        edge([C - 1, C], accept=acc(0, SINGLE), offered=[0], ret=[0, 1])]),
    dict(id="VP-NOC-06", reqs=["REQ-NOC-003"], events=[
        edge([C, C], rst_n=0), edge([C - 1, C], accept=acc(0, SINGLE), offered=[0, 2]),
        edge([C - 2, C], accept=acc(2, SINGLE), offered=[2])]),
    dict(id="VP-NOC-07", reqs=["REQ-NOC-004"], events=[
        edge([C, C], rst_n=0), edge([C - 1, C], accept=acc(0, HEAD), offered=[0, 2]),
        edge([C - 1, C]), edge([C - 2, C], accept=acc(0, BODY)),
        edge([C - 3, C], accept=acc(0, TAIL))]),
    dict(id="VP-NOC-08", reqs=["REQ-NOC-005"], events=[
        edge([C, C], rst_n=0), edge([C - 1, C], accept=acc(0, HEAD), offered=[0]),
        edge([C - 1, C]), edge([C - 1, C]),
        edge([C - 2, C], accept=acc(0, TAIL))]),
    dict(id="VP-NOC-09", reqs=["REQ-NOC-005"], events=[
        edge([C, C], rst_n=0), edge([C - 1, C], accept=acc(0, HEAD), offered=[0, 2]),
        edge([C - 2, C], accept=acc(0, TAIL)),
        edge([C - 3, C], accept=acc(2, SINGLE), offered=[0, 2])]),
    dict(id="VP-NOC-10", reqs=["REQ-NOC-004"], events=[
        edge([C, C], rst_n=0), edge([C, C - 1], accept=acc(1, SINGLE), offered=[1, 3]),
        edge([C, C - 2], accept=acc(3, SINGLE), offered=[3])]),
    dict(id="VP-NOC-11", reqs=["REQ-NOC-002"], events=[
        edge([C, C], rst_n=0), edge([C, C], ret=[1, 0], viol=(1, 0))]),
]


def _case(cid):
    return next(c for c in CASES if c["id"] == cid)


def _mut(cid, edge_no, **changes):
    case = json.loads(json.dumps(_case(cid)))
    case["events"][edge_no].update(changes)
    case["id"] = cid
    return case


# Fault controls: the same vectors with one observed behaviour altered, plus the
# checkpoint that must detect it. Each stands for an RTL fault of the same effect.
FAULTS = {
    "send_without_credit": (_mut("VP-NOC-03", 5, accept=acc(0, SINGLE), ret=[0, 0], post_credit=[0, C]), "send_credit"),
    "same_edge_return_rescues_send": (_mut("VP-NOC-03", 5, accept=acc(0, SINGLE), post_credit=[0, C]), "send_credit"),
    "send_charged_to_both_vc": (_mut("VP-NOC-05", 1, post_credit=[C - 1, C - 1]), "credit_post_vc0"),
    "return_lost_on_other_vc": (_mut("VP-NOC-05", 2, post_credit=[C - 1, C - 1]), "credit_post_vc1"),
    "same_vc_send_return_loses_credit": (_mut("VP-NOC-04", 2, post_credit=[C - 2, C]), "credit_post_vc0"),
    "interleave_other_packet": (_mut("VP-NOC-07", 3, accept=acc(2, BODY)), "owner_lock"),
    "owner_released_on_presentation": (_mut("VP-NOC-08", 3, accept=acc(2, SINGLE)), "owner_lock"),
    "round_robin_not_advanced": (_mut("VP-NOC-09", 3, accept=acc(0, SINGLE)), "round_robin"),
    "full_credit_return_not_flagged": (_mut("VP-NOC-11", 1, post_violation=[0, 0]), "violation_vc0"),
    "reset_keeps_credit": (_mut("VP-NOC-01", 0, post_credit=[C - 1, C]), "reset_credit"),
}


def summarize(results):
    return {s: sum(r["status"] == s for r in results) for s in ("pass", "fail", "unknown")}


def main():
    code = 0
    print("== normal control ==")
    for case in CASES:
        results, env = run(case)
        st = summarize(results)
        print("%s %s env_violations=%d" % (case["id"], st, len(env)))
        if st["fail"]:
            code = 1
            print("  INVALID normal control FAIL:", [r for r in results if r["status"] == "fail"])
    print("== fault controls (separate log) ==")
    killed = 0
    for name, (case, checkpoint) in FAULTS.items():
        results, _ = run(case)
        hit = any(r["status"] == "fail" and r["checkpointId"] == checkpoint for r in results)
        killed += hit
        print("%s detected_by=%s %s" % (name, checkpoint, "KILLED" if hit else "SURVIVED"))
        code |= 0 if hit else 1
    print("killed %d/%d" % (killed, len(FAULTS)))
    return code


if __name__ == "__main__":
    sys.exit(main())
