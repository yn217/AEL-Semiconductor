"""Verification pattern inspection (docs/56 9.2). Pure checks; nothing is executed."""
import re

ORDER = ("precondition", "stimulus", "expectedRef", "observation",
         "obligation", "approval", "evidence")
_TBD = re.compile(r"^\s*(tbd|tbc|todo|未定|未確定)\s*$", re.I)


def _d(stage, code, subject, message, severity="error"):
    return {"stage": stage, "code": code, "subject": subject,
            "message": message, "severity": severity}


def _find_cycle(deps):
    state, found = {}, set()

    def visit(node, path):
        state[node] = 1
        for nxt in deps.get(node, ()):
            if nxt not in deps:
                continue
            if state.get(nxt) == 1:
                found.update(path[path.index(nxt):] if nxt in path else [node, nxt])
            elif nxt not in state:
                visit(nxt, path + [nxt])
        state[node] = 2

    for n in deps:
        if n not in state:
            visit(n, [n])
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
        for dep in deps[ref]:
            if dep not in known and dep not in domains:
                out.append(_d("stimulus", "unknown-step", dep, f"{ref} dependsOn unknown step"))
            elif (row.get("offset") is not None and domains.get(dep) is not None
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
    for p in pattern.get("preconditions", []):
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
        if _TBD.match(str(c.get("expected") or "")) and pattern.get("lifecycle") in ("reviewed", "approved"):
            out.append(_d("approval", "tbd-approved", c.get("id"), "TBD expected cannot be approved"))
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
    wanted = {"all": list(range(1, n + 1)), "first": [1], "last": [n]}[repeat_policy]
    results = [_eval_one(cp, observations.get(i, _MISSING)) for i in wanted]
    if "fail" in results:
        status = "fail"
    elif "unknown" in results:
        status = "unknown"
    else:
        status = "pass"
    return dict(id=cp["id"], status=status, evaluated=wanted,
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
        if result == "na":
            counted = "na" if cp.get("naApproved") is True else None
        elif fresh == "current" and result in ("pass", "fail"):
            counted = result
        items.append(dict(id=cid, required=cp.get("required") is True, result=result,
                          freshness=fresh, counted=counted, mismatch=mismatch))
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
    all NA -> NA, otherwise incomplete (not_run, demo, stale, unknown never count as pass)."""
    states = list(states)
    if not states:
        return "incomplete"
    if "fail" in states:
        return "fail"
    if all(s == "pass" for s in states):
        return "pass"
    if all(s in ("NA", "na") for s in states):
        return "NA"
    return "incomplete"


def repeat_status(repeat, iteration_passed):
    """pass only when every one of the `repeat` iterations is evaluated and passed."""
    if isinstance(repeat, bool) or not isinstance(repeat, int) or repeat <= 0:
        return "incomplete"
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
    elif expected is None or (isinstance(expected, str) and _TBD.match(expected)):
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
    by = {r["checkpointId"]: r["status"] for r in results}
    sts = [by.get(c, "not_run") for c in required_ids]
    if not sts:
        return "unknown"
    if "fail" in sts:
        return "fail"
    if all(s == "pass" for s in sts):
        return "pass"
    return "unknown" if "unknown" in sts else "not_run"


def is_gold_approved(scenario):
    """The 33 scenarios are review candidates; approval needs a recorded independent reviewer."""
    a = scenario.get("goldApproval") or {}
    return bool(a.get("reviewer")) and a.get("reviewer") != scenario.get("author")
