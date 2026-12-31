"""Verification pattern inspection (docs/56 9.2). Pure checks; nothing is executed."""
import re

ORDER = ("precondition", "stimulus", "expectedRef", "observation",
         "obligation", "approval", "evidence")
_TBD = re.compile(r"^\s*(tbd|tbc|todo|未定|未確定)\s*$", re.I)


def is_tbd(text):
    return bool(_TBD.match(str(text or "")))


def _d(stage, code, subject, message, severity="error"):
    return {"stage": stage, "code": code, "subject": subject,
            "message": message, "severity": severity}


def _find_cycle(deps):
    state, found = {}, set()
    for root in deps:
        if root in state:
            continue
        path, positions = [root], {root: 0}
        stack = [iter(deps.get(root, ()))]
        state[root] = 1
        while stack:
            try:
                nxt = next(stack[-1])
            except StopIteration:
                node = path.pop()
                positions.pop(node)
                state[node] = 2
                stack.pop()
                continue
            if nxt not in deps:
                continue
            if state.get(nxt) == 1:
                found.update(path[positions[nxt]:])
            elif nxt not in state:
                state[nxt] = 1
                positions[nxt] = len(path)
                path.append(nxt)
                stack.append(iter(deps.get(nxt, ())))
    return sorted(found, key=str)


def _repeat_diag(ref, rep):
    if isinstance(rep, bool) or not isinstance(rep, int):
        return _d("stimulus", "manual-repeat", ref,
                  "non-numeric repeat needs manual confirmation; not executed", "manual")
    if rep <= 0:
        return _d("stimulus", "bad-repeat", ref, "repeat must be > 0")
    return None


def check_schedule(pattern, schedule):
    """Step schedule checks; the schedule is a later extension and optional."""
    out = []
    known = {s.get("id") for s in pattern.get("stimulus", [])}
    seen, deps, domains = set(), {}, {}
    for row in schedule:
        ref = row.get("stepRef")
        if ref in seen:
            out.append(_d("stimulus", "duplicate-step", ref, "step scheduled twice"))
        seen.add(ref)
        if ref not in known:
            out.append(_d("stimulus", "unknown-step", ref, "stepRef is not a stimulus id"))
        deps[ref] = list(row.get("dependsOn") or [])
        domains[ref] = row.get("domainRef")
    for row in schedule:
        ref = row.get("stepRef")
        if row.get("endCondition"):
            out.append(_d("stimulus", "manual-end-condition", ref,
                          "natural-language end condition needs manual confirmation; not executed", "manual"))
        for dep in deps[ref]:
            if dep not in known and dep not in domains:
                out.append(_d("stimulus", "unknown-step", dep, f"{ref} dependsOn unknown step"))
            elif (row.get("offset") not in (None, 0) and domains.get(dep) is not None
                  and domains[dep] != row.get("domainRef")):
                out.append(_d("stimulus", "cross-domain-offset", ref,
                              f"offset mixes domain {row.get('domainRef')} and {domains[dep]}"))
        if "repeat" in row:
            r = _repeat_diag(ref, row["repeat"])
            if r:
                out.append(r)
    cyc = _find_cycle(deps)
    if cyc:
        out.append(_d("stimulus", "dependency-cycle", ",".join(map(str, cyc)), "dependsOn forms a cycle"))
    return out


def inspect_pattern(pattern, obligations=None, schedule=None, evidence=None):
    """Diagnostics in ORDER plus status. obligations: {id: record};
    evidence: None (not supplied -> unknown) or {checkpointId: result}."""
    obligations = obligations or {}
    out = []
    pre_ids = set()
    for p in pattern.get("preconditions", []):
        if p.get("id") in pre_ids:
            out.append(_d("precondition", "duplicate-precondition", p.get("id"), "duplicate precondition id"))
        pre_ids.add(p.get("id"))
        if not str(p.get("text", "")).strip():
            out.append(_d("precondition", "empty-precondition", p.get("id"), "empty text"))
    steps = pattern.get("stimulus", [])
    if not steps:
        out.append(_d("stimulus", "missing-stimulus", pattern.get("id"), "no stimulus: insufficient"))
    ids = set()
    for s in steps:
        if s.get("id") in ids:
            out.append(_d("stimulus", "duplicate-step", s.get("id"), "duplicate stimulus id"))
        ids.add(s.get("id"))
        r = _repeat_diag(s.get("id"), s.get("repeat"))
        if r:
            out.append(r)
    if schedule:
        out += check_schedule(pattern, schedule)
    cps = pattern.get("expected", [])
    if not cps:
        out.append(_d("expectedRef", "missing-expected", pattern.get("id"), "no checkpoint: insufficient"))
    seen, obl_union = set(), set()
    for c in cps:
        cid = c.get("id")
        if not str(c.get("expected") or "").strip():
            out.append(_d("expectedRef", "missing-value", cid, "no expected value: insufficient"))
        if cid in seen:
            out.append(_d("expectedRef", "duplicate-checkpoint", cid, "duplicate checkpoint id"))
        seen.add(cid)
        if c.get("stimulusRef") not in ids:
            out.append(_d("expectedRef", "unknown-step", cid,
                          f"stimulusRef {c.get('stimulusRef')} is not a stimulus id"))
        if not str(c.get("timing") or "").strip():
            out.append(_d("expectedRef", "missing-timing", cid, "no expected time point: insufficient"))
        if not c.get("observables"):
            out.append(_d("observation", "missing-observable", cid, "no observation point: insufficient"))
        for ref in c.get("obligationRefs") or []:
            obl_union.add(ref)
            if ref not in obligations:
                out.append(_d("obligation", "unknown-obligation", cid, f"{ref} not found"))
    reqs = set(pattern.get("requirements", []))
    obl_reqs = {obligations[r].get("requirementId") for r in obl_union if r in obligations}
    if reqs != obl_reqs and all(r in obligations for r in obl_union):
        out.append(_d("obligation", "requirement-mismatch", pattern.get("id"),
                      f"requirements {sorted(reqs)} != obligation requirements {sorted(obl_reqs, key=str)}"))
    for c in cps:
        if is_tbd(c.get("expected")):
            if pattern.get("lifecycle") in ("reviewed", "approved"):
                out.append(_d("approval", "tbd-approved", c.get("id"), "TBD expected cannot be approved"))
            else:
                out.append(_d("expectedRef", "tbd-expected", c.get("id"),
                              "expected is undefined; retain as draft", "manual"))
    if evidence is not None:
        for c in cps:
            if c.get("id") not in evidence:
                out.append(_d("evidence", "missing-evidence", c.get("id"), "no evidence", "warning"))
    out.sort(key=lambda x: ORDER.index(x["stage"]))
    if any(x["severity"] == "error" for x in out):
        status = "invalid"
    elif any(x["severity"] == "manual" for x in out):
        status = "manual-review"
    elif evidence is None:
        status = "unknown"
    else:
        status = "checked"
    return {"patternId": pattern.get("id"), "status": status, "diagnostics": out,
            "evidence": "unknown" if evidence is None else "supplied"}


# FIFO detail example of docs/56 9.3: independent checkpoints and aggregate status.

REPEAT_POLICIES = ("all", "first", "last")
_MISSING = object()

FULL_WRITE_ONLY = dict(
    id="PAT-FULL-WRITE", pre=dict(rst_n=1, occupancy=8, rd_en=0),
    stimulus=dict(signal="wr_en", value=1, edges=3), repeat=3,
    checkpoints=[
        dict(id="CP1", signal="wr_accept", phase="sample", expect=0),
        dict(id="CP2", signal="wr_ptr", phase="post", expect="hold"),
        dict(id="CP3", signal="occupancy", phase="post", expect=8),
        dict(id="CP4", signal="memory", phase="post", expect="unchanged")])
FULL_READ_WRITE = dict(
    id="PAT-FULL-RW", pre=dict(rst_n=1, occupancy=8, rd_en=1),
    stimulus=dict(signal="wr_en", value=1, edges=1), repeat=1,
    checkpoints=[
        dict(id="CP1", signal="wr_accept", phase="sample", expect=0),
        dict(id="CP2", signal="rd_accept", phase="sample", expect=1),
        dict(id="CP3", signal="occupancy", phase="post", expect=7)])


def _eval_one(cp, obs):
    """pass/fail/unknown for one observation; never guessed."""
    if obs is _MISSING or obs is None:
        return "unknown"
    expect = cp["expect"]
    if expect in ("hold", "unchanged"):
        if not isinstance(obs, dict) or "before" not in obs or "after" not in obs:
            return "unknown"
        return "pass" if obs["before"] == obs["after"] else "fail"
    if isinstance(obs, bool) or not isinstance(obs, int):
        return "unknown"
    return "pass" if obs == expect else "fail"


def evaluate_checkpoint(cp, pattern, observations, repeat_policy):
    """observations: {iteration(1-based): value}. Each checkpoint is judged alone."""
    if repeat_policy not in REPEAT_POLICIES:
        return dict(id=cp["id"], status="unknown", reason="repeat policy not specified",
                    evaluated=[])
    n = pattern["repeat"]
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        return dict(id=cp["id"], status="unknown", reason="invalid repeat", evaluated=[])
    if repeat_policy == "all":
        # Inspect supplied iterations only; a large repeat must not allocate a full range.
        wanted = sorted(i for i in observations if type(i) is int and 1 <= i <= n)
        missing = n - len(wanted)
    else:
        wanted = [1 if repeat_policy == "first" else n]
        missing = int(wanted[0] not in observations)
    results = [_eval_one(cp, observations.get(i, _MISSING)) for i in wanted]
    if "fail" in results:
        status = "fail"
    elif missing or "unknown" in results:
        status = "unknown"
    else:
        status = "pass"
    return dict(id=cp["id"], status=status, evaluated=wanted, missingCount=missing,
                reason=None if status != "unknown" else "observation missing or malformed")


def evaluate_pattern(pattern, observations, repeat_policy=None, not_applicable=False):
    """observations: {checkpointId: {iteration: value}}; no PASS is carried between checkpoints."""
    if not pattern.get("checkpoints"):
        return dict(status="incomplete", checkpoints=[], reason="no checkpoints")
    results = [evaluate_checkpoint(cp, pattern, observations.get(cp["id"], {}), repeat_policy)
               for cp in pattern["checkpoints"]]
    states = {r["status"] for r in results}
    if "fail" in states:
        status = "fail"
    elif states == {"pass"}:
        status = "pass"
    elif not_applicable and states == {"unknown"} and not any(observations.values()):
        status = "NA"
    else:
        status = "incomplete"
    return dict(status=status, checkpoints=results, repeatPolicy=repeat_policy,
                repeatNote=None if repeat_policy in REPEAT_POLICIES else "repeat evaluation unspecified")

# Pattern-level verdict aggregation (docs/56 9.4, docs/09 status rules).

RESULTS = ("pass", "fail", "not_run", "inconclusive", "blocked", "na")
FRESHNESS = ("current", "stale", "demo", "blocked", "none")


def pattern_verdict(profile_id, snapshot_id, checkpoints):
    """checkpoints: dicts {id, required, result, freshness, profileId?, snapshotId?, naApproved?}.

    Result and freshness are reported separately. Only current evidence from the
    same profile/snapshot counts; anything else leaves the checkpoint unjudged.
    """
    if not isinstance(checkpoints, list):
        raise ValueError("checkpoints must be a list")
    seen, items = set(), []
    for cp in checkpoints:
        cid = cp.get("id")
        if not cid or cid in seen:
            raise ValueError(f"checkpoint id missing or duplicated: {cid!r}")
        seen.add(cid)
        result, fresh = cp.get("result", "not_run"), cp.get("freshness", "none")
        if result not in RESULTS or fresh not in FRESHNESS:
            raise ValueError(f"unknown result/freshness for {cid}: {result}/{fresh}")
        mismatch = (cp.get("profileId", profile_id) != profile_id
                    or cp.get("snapshotId", snapshot_id) != snapshot_id)
        if mismatch:
            fresh = "none"
        counted = None
        if result == "na" and not mismatch:
            counted = "na" if cp.get("naApproved") is True else None
        elif fresh == "current" and result in ("pass", "fail"):
            counted = result
        refs = cp.get("sourceAnchorRefs") or []
        if not isinstance(refs, list) or not all(isinstance(r, str) for r in refs):
            raise ValueError("invalid source anchors for " + str(cid))
        items.append(dict(id=cid, required=cp.get("required") is True, result=result,
                          freshness=fresh, counted=counted, mismatch=mismatch,
                          sourceAnchorRefs=[] if mismatch else refs))
    required = [i for i in items if i["required"]]
    if not required:
        status, reason = "unknown", "no required checkpoint"
    elif any(i["counted"] == "fail" for i in required):
        status, reason = "fail", "required checkpoint failed"
    elif all(i["counted"] == "pass" for i in required):
        status, reason = "pass", "all required checkpoints passed"
    elif all(i["counted"] == "na" for i in required):
        status, reason = "na", "all required checkpoints approved NA"
    elif any(i["counted"] == "na" for i in required) and all(i["counted"] in ("pass", "na") for i in required):
        status, reason = "unknown", "pass/NA mix is not defined by the spec"
    else:
        status, reason = "incomplete", "required checkpoint not passed"
    return dict(status=status, reason=reason, profileId=profile_id, snapshotId=snapshot_id,
                checkpoints=items)


def aggregate_pattern_status(states):
    """docs/09 rules over mandatory checkpoint states: any fail -> fail, all pass -> pass,
    all NA -> NA, otherwise incomplete (not_run, demo, stale, unknown never count as pass);
    no states at all is unknown."""
    states = list(states)
    if not states:
        return "unknown"
    if "fail" in states:
        return "fail"
    if all(s == "pass" for s in states):
        return "pass"
    if all(s in ("NA", "na") for s in states):
        return "NA"
    return "incomplete"


def repeat_status(repeat, iteration_passed):
    """pass only when every one of the `repeat` iterations is evaluated and passed; an invalid repeat is unknown."""
    if isinstance(repeat, bool) or not isinstance(repeat, int) or repeat <= 0:
        return "unknown"
    if len(iteration_passed) == repeat and all(v is True for v in iteration_passed):
        return "pass"
    return "incomplete"


# --- IP oracle common contract (docs/ip-independent-oracle-contract.md 2-3) ---
INPUT_FIELDS = ("fixtureId", "sourceDigest", "profileId", "initialState", "events",
                "assumptions", "oracleVersion")
EVENT_FIELDS = ("domain", "edge", "phase", "inputs", "observedHandshake")
PHASES = ("pre", "sample", "post")


def validate_oracle_input(oi, expected_profile=None, expected_digest=None):
    """Diagnostics for an OracleInput; wrong profile/digest is never silently accepted."""
    out = []
    for f in INPUT_FIELDS:
        if oi.get(f) is None:
            out.append(_d("evidence", "missing-field", f, f"OracleInput.{f} required"))
    if expected_profile and oi.get("profileId") not in (None, expected_profile):
        out.append(_d("evidence", "profile-mismatch", "profileId",
                      f"{oi.get('profileId')} != {expected_profile}"))
    if expected_digest and oi.get("sourceDigest") not in (None, expected_digest):
        out.append(_d("evidence", "digest-mismatch", "sourceDigest", "source digest differs"))
    for i, ev in enumerate(oi.get("events") or []):
        for f in EVENT_FIELDS:
            if f not in ev:
                out.append(_d("evidence", "missing-event-field", f"events[{i}].{f}", "required"))
        if ev.get("phase") is not None and ev["phase"] not in PHASES:
            out.append(_d("evidence", "bad-phase", f"events[{i}]", f"phase must be one of {PHASES}"))
    return out


def sync_fifo_expected_accept(queue_len, depth, wr_req, rd_req, reset=False):
    """Both acceptances from the pre-edge queue length; same-edge read does not free space."""
    if reset:
        return {"wr": False, "rd": False}
    return {"wr": bool(wr_req) and queue_len < depth, "rd": bool(rd_req) and queue_len > 0}


def judge_checkpoint(case_id, checkpoint_id, requirement_refs, expected, actual,
                     event_ref=None, environment_violation=None, observed=True):
    """OracleResult. Unobserved/undefined expected -> unknown; violation is a separate axis."""
    if not observed or actual is None:
        status, reason = "unknown", "not observed"
    elif expected is None or (isinstance(expected, str) and is_tbd(expected)):
        status, reason = "unknown", "expected undefined (TBD)"
    elif expected == actual:
        status, reason = "pass", "match"
    else:
        status, reason = "fail", "mismatch"
    return {"caseId": case_id, "checkpointId": checkpoint_id,
            "requirementRefs": list(requirement_refs), "expected": expected, "actual": actual,
            "status": status, "reason": reason, "eventRef": event_ref,
            "environmentViolation": environment_violation or None}


def aggregate_results(results, required_ids):
    """Overall pass only when every required checkpoint passed; partial PASS is not carried over."""
    by = {}
    for r in results:
        cid = r["checkpointId"]
        if cid in by:
            raise ValueError(f"duplicate checkpoint result: {cid}")
        by[cid] = r["status"]
    sts = [by.get(c, "not_run") for c in required_ids]
    if not sts:
        return "unknown"
    if "fail" in sts:
        return "fail"
    if all(s == "pass" for s in sts):
        return "pass"
    return "unknown" if "unknown" in sts else "not_run"


def _chk(out, case, cp, refs, exp, act, ev, **kw):
    out.append(judge_checkpoint(case, cp, refs, exp, act, event_ref=ev, **kw))


class SyncFifoOracle:
    """Independent ledger for contract section 3 (32x8, non-fall-through)."""

    def __init__(self, depth=32, case_id="sync_fifo"):
        self.depth, self.case, self.queue = depth, case_id, []
        self.wcount = self.rcount = 0

    def step(self, ev, reset, wr_req, wr_data, rd_req, obs):
        """obs keys: wr_accept rd_accept wptr rptr rd_valid rd_data (missing -> unknown)."""
        out, o = [], (lambda k: obs.get(k))
        c = lambda cp, e, a: _chk(out, self.case, cp, ["sync-fifo"], e, a, ev)
        if reset:
            self.queue, self.wcount, self.rcount = [], 0, 0
            for k in ("wptr", "rptr", "rd_valid", "rd_data"):
                c(k, 0, o(k))
            return out
        exp = sync_fifo_expected_accept(len(self.queue), self.depth, wr_req, rd_req)
        c("wr_accept", exp["wr"], None if o("wr_accept") is None else bool(o("wr_accept")))
        c("rd_accept", exp["rd"], None if o("rd_accept") is None else bool(o("rd_accept")))
        head = self.queue[0] if exp["rd"] else None
        if exp["rd"]:
            self.queue.pop(0)
            self.rcount += 1
        if exp["wr"]:
            self.queue.append(wr_data)
            self.wcount += 1
        c("wptr", self.wcount % self.depth, o("wptr"))
        c("rptr", self.rcount % self.depth, o("rptr"))
        c("rd_valid", 1 if exp["rd"] else 0, o("rd_valid"))
        if exp["rd"]:
            c("rd_data", head, o("rd_data"))
        return out


def gray(b):
    return b ^ (b >> 1)


class AsyncFifoOracle:
    """Contract section 4: ordering ledger and Gray checks only; flag release cycle is TBD."""

    def __init__(self, case_id="async_fifo"):
        self.case, self.ledger = case_id, []

    def reset(self):
        self.ledger = []

    def write(self, ev, accepted, data, local_ready_expected=None):
        if accepted:
            self.ledger.append(data)

    def read(self, ev, accepted, data):
        out = []
        if accepted:
            exp = self.ledger.pop(0) if self.ledger else None
            _chk(out, self.case, "read-order", ["async-fifo"], exp, data, ev,
                 observed=True)
        return out

    def gray_sent(self, ev, binary, observed_gray):
        out = []
        _chk(out, self.case, "gray-encode", ["async-fifo"], gray(binary), observed_gray, ev)
        return out

    @staticmethod
    def gray_step_ok(prev, new, accepted_count=1):
        """Consecutive single acceptance changes exactly one bit (sampled jumps are not checked)."""
        return accepted_count == 1 and bin(prev ^ new).count("1") == 1

    def flag_release(self, ev, observed_cycle):
        out = []
        _chk(out, self.case, "flag-release-cycle", ["async-fifo"], "TBD", observed_cycle, ev)
        return out


class AxiWriteArbiterOracle:
    """Contract section 5: 2 initiators, 1 outstanding, INCR only."""

    def __init__(self, case_id="axi_arb"):
        self.case, self.last_grant = case_id, None
        self.reset()

    def reset(self):
        self.owner = self.payload = None
        self.target_aw = False
        self.w_count = 0
        self.violations = []

    def select(self, ev, reqs, observed_owner):
        """Pre-state arbitration; with no outstanding AW. RR needs a known previous grant."""
        out = []
        if self.owner is not None:
            return out
        req = [i for i in (0, 1) if reqs[i]]
        if len(req) == 1:
            exp = req[0]
        elif len(req) == 2:
            exp = None if self.last_grant is None else 1 - self.last_grant
        else:
            return out
        _chk(out, self.case, "idle-select", ["axi-arb"], exp, observed_owner, ev)
        return out

    def accept_aw(self, ev, initiator, payload):
        if self.owner is not None:
            return False
        self.owner, self.payload, self.last_grant = initiator, payload, initiator
        self.target_aw, self.w_count = False, 0
        return True

    def target_aw_handshake(self):
        if self.owner is not None:
            self.target_aw = True

    def expected_w_ready(self, initiator):
        return self.owner == initiator and self.target_aw

    def accept_w(self, ev, initiator, last):
        """Environment violation on LEN/LAST mismatch; recovery is unknown. Never releases."""
        out = []
        if not self.expected_w_ready(initiator):
            return out
        self.w_count += 1
        length = self.payload.get("len", 0) + 1
        bad = (last and self.w_count != length) or (not last and self.w_count >= length)
        if bad:
            self.violations.append("LEN/LAST mismatch")
            out.append(judge_checkpoint(self.case, "recovery", ["axi-arb"], "TBD", None,
                                        event_ref=ev, environment_violation="LEN/LAST"))
        return out

    def b_handshake(self, bid):
        out = []
        if self.owner is None:
            return out
        _chk(out, self.case, "bid", ["axi-arb"], self.payload.get("id"), bid, None)
        self.owner = self.payload = None
        self.target_aw, self.w_count = False, 0
        return out

    def fairness(self, ev, observed):
        return [judge_checkpoint(self.case, "fairness", ["axi-arb"], "TBD", observed, event_ref=ev)]


class MshrOracle:
    """Contract section 6: pre-state classification (4 shared entries, 2 waiters each)."""
    ENTRIES, WAITERS = 4, 2

    def __init__(self, case_id="mshr"):
        self.case = case_id
        self.entries = [None] * self.ENTRIES  # {line, waiters, state}

    def classify(self, line):
        """Returns (action, entry) from the pre state. Free entry is lowest index (evaluation proposal)."""
        for i, e in enumerate(self.entries):
            if e and e["line"] == line:
                if e["state"] == "RESPOND" or len(e["waiters"]) >= self.WAITERS:
                    return "stall", i
                return "merge", i
        for i, e in enumerate(self.entries):
            if e is None:
                return "allocate", i
        return "stall", None

    def edge(self, ev, cmd=None, refill_line=None, response_done=None, observed_action=None):
        """cmd=(line, waiter). All decisions use the pre state; response_done frees only after the edge."""
        out, pre_action = [], None
        if cmd:
            pre_action = self.classify(cmd[0])
        known = {e["line"] for e in self.entries if e}
        if refill_line is not None and refill_line not in known:
            out.append(judge_checkpoint(self.case, "refill", ["mshr"], "TBD", None,
                                        event_ref=ev, environment_violation="unknown refill"))
            refill_line = None
        if pre_action and pre_action[0] == "allocate":
            self.entries[pre_action[1]] = {"line": cmd[0], "waiters": [cmd[1]], "state": "WAIT"}
        elif pre_action and pre_action[0] == "merge":
            self.entries[pre_action[1]]["waiters"].append(cmd[1])
        if refill_line is not None:
            for e in self.entries:
                if e and e["line"] == refill_line:
                    e["state"] = "RESPOND"
        if response_done is not None and self.entries[response_done]:
            self.entries[response_done] = None
        if pre_action:
            out.append(judge_checkpoint(self.case, "command-action", ["mshr"], pre_action[0],
                                        observed_action, event_ref=ev))
        return out, pre_action

    def fairness(self, ev, observed):
        return judge_checkpoint(self.case, "fairness", ["mshr"], "TBD", observed, event_ref=ev)


class NocCreditOracle:
    """Contract section 7: per-VC credit ledger (2 VC, capacity 4)."""

    def __init__(self, vcs=2, cap=4, case_id="noc"):
        self.case, self.cap, self.credit = case_id, cap, [cap] * vcs

    def can_send(self, vc):
        return self.credit[vc] > 0

    def edge(self, ev, sends=None, returns=None):
        """sends/returns: {vc: bool}. send allowed only by pre credit; no saturation hiding."""
        out, sends, returns = [], sends or {}, returns or {}
        nxt = list(self.credit)
        for vc in range(len(self.credit)):
            s, r = bool(sends.get(vc)), bool(returns.get(vc))
            if s and self.credit[vc] <= 0:
                out.append(judge_checkpoint(self.case, f"vc{vc}-send", ["noc"], False, True,
                                            event_ref=ev))
                s = False
            nxt[vc] = self.credit[vc] - s + r
            if nxt[vc] > self.cap:
                out.append(judge_checkpoint(self.case, f"vc{vc}-return", ["noc"], "TBD", None,
                                            event_ref=ev, environment_violation="credit overflow"))
        self.credit = nxt
        return out

    @staticmethod
    def releases_credit(flit_type, accepted):
        return bool(accepted) and flit_type in ("tail", "single")


def is_gold_approved(scenario):
    """The 33 scenarios are review candidates; approval needs a recorded independent reviewer."""
    a = scenario.get("goldApproval") or {}
    author, reviewer = scenario.get("author"), a.get("reviewer")
    return (isinstance(author, str) and bool(author.strip()) and
            isinstance(reviewer, str) and bool(reviewer.strip()) and
            reviewer.strip() != author.strip())
