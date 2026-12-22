"""Verification sign-off: data types (docs/66 §9.1, CANDIDATE contract: schemas/verification-signoff-candidate.schema.json)
and gate evaluation in the fixed order of docs/66 §9.2 (review draft).

Structural validation only for the types: no pass/fail is derived there, no digest algorithm or threshold is assumed, and a
value the spec does not define (status, decision, kind) is reported as `unknown` instead of being guessed or coerced.
"""
import hashlib
import json

STATUS = ("pass", "fail", "incomplete", "NA")

TYPES = {
    "SignoffBaseline": dict(
        str=("snapshotId", "requirementDigest", "obligationDigest", "policyVersion"),
        lst=("profileRefs", "selectedRunRefs", "aggregationPolicyRefs", "waiverRefs"), nonempty=("profileRefs",)),
    "GateDefinition": dict(
        str=("id", "kind", "criterion"), lst=("requiredEvidenceKinds",), boolean=("required",), obj=("scope",)),
    "GateResult": dict(
        str=("gateRef",), lst=("memberRefs", "blockingRefs", "riskRefs", "evidenceRefs"), text=("reason",)),
    "ReviewDecision": dict(
        str=("baselineDigest", "gateResultDigest", "actorRef", "decision", "at"), text=("reason",)),
}


def _f(code, type_name, field=None, message=""):
    return dict(code=code, type=type_name, field=field, message=message)


def validate(type_name, record):
    """Return findings (empty list = structurally valid). Unknown fields are reported, never dropped."""
    spec = TYPES.get(type_name)
    if spec is None:
        return [_f("UNKNOWN_TYPE", type_name)]
    if not isinstance(record, dict):
        return [_f("NOT_OBJECT", type_name)]
    findings = []
    expected = [k for g in ("str", "lst", "boolean", "obj", "text") for k in spec.get(g, ())]
    if type_name == "GateResult":
        expected.append("status")
    for key in expected:
        if key not in record:
            findings.append(_f("MISSING_FIELD", type_name, key))
    for key in record:
        if key not in expected:
            findings.append(_f("UNKNOWN_FIELD", type_name, key))
    for key in spec.get("str", ()):
        if key in record and (not isinstance(record[key], str) or not record[key].strip()):
            findings.append(_f("BAD_STRING", type_name, key, "non-empty string required"))
    for key in spec.get("text", ()):
        if key in record and not isinstance(record[key], str):
            findings.append(_f("BAD_STRING", type_name, key, "string required"))
    for key in spec.get("lst", ()):
        if key not in record:
            continue
        value = record[key]
        if not isinstance(value, list) or any(not isinstance(v, str) or not v for v in value):
            findings.append(_f("BAD_LIST", type_name, key, "list of non-empty strings required"))
        elif len(set(value)) != len(value):
            findings.append(_f("DUPLICATE_ITEM", type_name, key))
        elif key in spec.get("nonempty", ()) and not value:
            findings.append(_f("EMPTY_LIST", type_name, key))
    for key in spec.get("boolean", ()):
        if key in record and type(record[key]) is not bool:
            findings.append(_f("BAD_BOOLEAN", type_name, key))
    for key in spec.get("obj", ()):
        if key in record and (not isinstance(record[key], dict) or not record[key]):
            findings.append(_f("BAD_OBJECT", type_name, key, "non-empty object required"))
    return findings


def validate_gate_result(record):
    """GateResult: status must be pass/fail/incomplete/NA; any other value is `unknown`, never mapped to a status."""
    findings = validate("GateResult", record)
    if isinstance(record, dict) and "status" in record:
        if record["status"] not in STATUS or not isinstance(record["status"], str):
            findings.append(_f("UNKNOWN_STATUS", "GateResult", "status", "status must be one of %s" % ", ".join(STATUS)))
        elif record["status"] == "NA" and not record.get("evidenceRefs"):
            findings.append(_f("NA_WITHOUT_BASIS", "GateResult", "evidenceRefs", "NA requires an approval basis (docs/66 §9.2)"))
    return findings


def check_consistency(definitions, results, decision=None, baseline_digest=None, gate_result_digest=None):
    """Cross-record checks. Digests are compared only when the caller supplies them; none is computed here."""
    findings, ids = [], {}
    for d in definitions:
        if d.get("id") in ids:
            findings.append(_f("DUPLICATE_GATE", "GateDefinition", "id", str(d.get("id"))))
        ids[d.get("id")] = d
    seen = set()
    for r in results:
        ref = r.get("gateRef")
        if ref not in ids:
            findings.append(_f("UNDEFINED_GATE", "GateResult", "gateRef", str(ref)))
        if ref in seen:
            findings.append(_f("DUPLICATE_RESULT", "GateResult", "gateRef", str(ref)))
        seen.add(ref)
    for gid, d in ids.items():
        if d.get("required") is True and gid not in seen:
            findings.append(_f("REQUIRED_GATE_UNEVALUATED", "GateDefinition", "id", str(gid)))
    if decision is not None:
        for key, given in (("baselineDigest", baseline_digest), ("gateResultDigest", gate_result_digest)):
            if given is None:
                findings.append(_f("DIGEST_UNVERIFIED", "ReviewDecision", key, "no digest supplied; match is unknown"))
            elif decision.get(key) != given:
                findings.append(_f("DIGEST_MISMATCH", "ReviewDecision", key))
    return findings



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
