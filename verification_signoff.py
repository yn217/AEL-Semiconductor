"""Sign-off gate evaluation in the fixed order of docs/66 section 9.2 (review draft)."""
import hashlib
import json

STAGES = ("scope", "gap", "links", "checkpoint", "coverage", "waiver", "review")
STATUSES = ("pass", "fail", "incomplete", "NA")
BASELINE_FIELDS = ("snapshotId", "profileRefs", "requirementDigest", "obligationDigest",
                   "policyVersion", "selectedRunRefs", "aggregationPolicyRefs", "waiverRefs")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf8")).hexdigest()


def baseline_digest(baseline):
    return _digest({k: baseline.get(k) for k in BASELINE_FIELDS})


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _nonblank(v):
    return isinstance(v, str) and bool(v.strip())


def gate_result(gate, baseline):
    """Return (status, reason). Unknown input is never promoted to pass."""
    raw = gate.get("status")
    if gate.get("stage") == "coverage" and raw in ("pass", "fail"):
        th, mv = gate.get("threshold"), gate.get("measured")
        if not _num(th):
            return "incomplete", "threshold undefined (no adoption criterion)"
        if not _num(mv):
            return "incomplete", "measured value unavailable"
        raw = "pass" if mv >= th else "fail"
    if raw not in STATUSES:
        return "incomplete", f"status {raw!r} is unknown/stale/unevaluated"
    if raw == "NA":
        if not _nonblank(gate.get("naApprovalRef")):
            return "incomplete", "NA without approval basis"
        return "NA", "approved NA"
    if raw == "pass":
        if gate.get("snapshotId") != baseline.get("snapshotId") or \
                gate.get("profileRef") not in (baseline.get("profileRefs") or []):
            return "incomplete", "evidence snapshot/profile differs from baseline (stale)"
        if gate.get("evidenceKind") in ("demo", "not_run") or not gate.get("evidenceRefs"):
            return "incomplete", "no current non-demo evidence"
    if gate.get("acceptedKnownFail") and raw in ("pass", "fail"):
        return "fail", "known FAIL acceptance is not a gate pass"
    return raw, gate.get("reason") or ""


def evaluate(signoff):
    baseline = signoff.get("baseline") or {}
    gates = signoff.get("gates") or []
    bdigest = baseline_digest(baseline)
    results = []
    for g in gates:
        status, reason = gate_result(g, baseline)
        if g.get("stage") not in STAGES[:-1]:
            status, reason = "incomplete", f"unknown stage {g.get('stage')!r}"
        results.append({"gateRef": g.get("id"), "stage": g.get("stage"), "required": g.get("required", True),
                        "status": status, "reason": reason, "evidenceRefs": g.get("evidenceRefs") or [],
                        "riskRefs": g.get("riskRefs") or [],
                        "acceptedKnownFail": bool(g.get("acceptedKnownFail"))})
    unknown_stage = [r["gateRef"] for r in results if r["stage"] not in STAGES[:-1]]
    stages = []
    blocking = list(unknown_stage)
    for stage in STAGES[:-1]:
        members = [r for r in results if r["stage"] == stage]
        why = ""
        if stage == "scope" and (signoff.get("scopeApproval") or {}).get("baselineDigest") != bdigest:
            st, why = "incomplete", "required scope not approved for this baseline"
        elif not members:
            st, why = "incomplete", "no gate defined for stage"
        else:
            bad = [r for r in members if r["required"] and r["status"] not in ("pass", "NA")]
            st = "fail" if any(r["status"] == "fail" for r in bad) else "incomplete" if bad else "pass"
        stages.append({"stage": stage, "status": st, "reason": why,
                       "memberRefs": [r["gateRef"] for r in members]})
        if st != "pass":
            blocking.append(stage)
        blocking += [r["gateRef"] for r in members if r["required"] and r["status"] not in ("pass", "NA")]
    gate_digest = _digest([[r["gateRef"], r["required"], r["status"]] for r in results])
    review = signoff.get("review")
    if blocking:
        rstatus, rwhy = "incomplete", "earlier stages not passing"
    elif not isinstance(review, dict):
        rstatus, rwhy = "incomplete", "human review missing"
    elif review.get("baselineDigest") != bdigest or review.get("gateResultDigest") != gate_digest:
        rstatus, rwhy = "incomplete", "review does not cover current baseline/gate results (stale)"
    elif not _nonblank(review.get("actorRef")) or review.get("actorType") != "human":
        rstatus, rwhy = "incomplete", "reviewer is not an identified human"
    elif review.get("decision") != "approved":
        rstatus, rwhy = "fail", "review not approved"
    else:
        rstatus, rwhy = "pass", ""
    stages.append({"stage": "review", "status": rstatus, "reason": rwhy, "memberRefs": []})
    if any(s["status"] == "fail" for s in stages):
        verdict = "fail"
    elif all(s["status"] == "pass" for s in stages):
        verdict = "pass"
    else:
        verdict = "incomplete"
    return {"verdict": verdict, "baselineDigest": bdigest, "gateResultDigest": gate_digest,
            "stages": stages, "gates": results, "blockingRefs": blocking,
            "exceptionCandidates": [r["gateRef"] for r in results if r["acceptedKnownFail"]],
            "unknownStageGates": unknown_stage}
