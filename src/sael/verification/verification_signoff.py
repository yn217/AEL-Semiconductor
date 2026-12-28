"""Verification sign-off (also: gate table, drill-down and export for manually registered data, doc 66 §9): data types (docs/66 §9.1, CANDIDATE contract: schemas/verification-signoff-candidate.schema.json)
and gate evaluation in the fixed order of docs/66 §9.2 (review draft).

Structural validation only for the types: no pass/fail is derived there, no digest algorithm or threshold is assumed, and a
value the spec does not define (status, decision, kind) is reported as `unknown` instead of being guessed or coerced.
"""
import hashlib
import json
from datetime import datetime
import math
from collections import Counter

from .evidence_audit_record import validate_evidence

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
    if type_name == "ReviewDecision" and isinstance(record.get("at"), str):
        try:
            at = datetime.fromisoformat(record["at"].replace("Z", "+00:00"))
            if at.tzinfo is None:
                raise ValueError("timezone missing")
        except ValueError:
            findings.append(_f("BAD_TIMESTAMP", type_name, "at", "timezone-aware date-time required"))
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
    return type(v) is int or (type(v) is float and math.isfinite(v))


def _nonblank(v):
    return isinstance(v, str) and bool(v.strip())


def _na_approved(gate_id, ref, approval, baseline, *, typed=False):
    """An NA reference alone cannot remove a required gate."""
    return (isinstance(approval, dict) and _nonblank(ref)
            and approval.get("id") == ref and approval.get("gateRef") == gate_id
            and approval.get("baselineDigest") == (digest(baseline) if typed else baseline_digest(baseline))
            and approval.get("actorType") == "human" and _nonblank(approval.get("actorRef"))
            and approval.get("decision") == "approved" and _nonblank(approval.get("reason")))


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
    if gate.get("acceptedKnownFail"):
        return "fail", "known FAIL acceptance is not a gate pass"
    if raw not in STATUSES:
        return "incomplete", f"status {raw!r} is unknown/stale/unevaluated"
    if raw == "NA":
        if not _na_approved(gate.get("id"), gate.get("naApprovalRef"), gate.get("naApproval"), baseline):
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


def evaluate_stages(signoff):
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
    duplicate_ids = {gid for gid, count in Counter(r["gateRef"] for r in results).items() if count > 1}
    stages = []
    blocking = list(unknown_stage) + list(duplicate_ids)
    for stage in STAGES[:-1]:
        members = [r for r in results if r["stage"] == stage]
        why = ""
        approval = signoff.get("scopeApproval") or {}
        if stage == "scope" and (approval.get("baselineDigest") != bdigest
                or approval.get("actorType") != "human" or not _nonblank(approval.get("actorRef"))
                or approval.get("decision") not in ("approve", "approved")):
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
    gate_digest = _digest(dict(definitions=gates, results=results))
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


def digest(value):
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf8")).hexdigest()


def _evidence_state(item, baseline):
    """Classify one evidence item: ok / fail / demo / unexecuted / stale / unknown."""
    if item.get("demo") or item.get("origin") == "demo":
        return "demo"
    if not _nonblank(item.get("ref")):
        return "unknown"
    if item.get("snapshotId") != baseline["snapshotId"] or item.get("profile") not in baseline["profileRefs"]:
        return "stale"
    refs = baseline.get("selectedRunRefs")
    if refs is not None and item.get("runRef") not in refs:
        return "stale"
    if item.get("executed") is not True:
        return "unexecuted"
    status = item.get("status")
    if status == "pass":
        return "ok"
    if status == "fail":
        return "fail"
    return "unknown"


def _member_state(member, required_kinds, baseline):
    states = {}
    for kind in required_kinds:
        items = [e for e in member.get("evidence", []) if e.get("kind") == kind]
        if not items:
            states[kind] = "missing"
            continue
        found = [_evidence_state(e, baseline) for e in items]
        for s in ("fail", "ok"):
            if s in found:
                states[kind] = s
                break
        else:
            states[kind] = found[0]
    if any(s == "fail" for s in states.values()):
        return "fail", states
    if required_kinds and all(s == "ok" for s in states.values()):
        return "pass", states
    return "incomplete", states


def _evaluate_members_gate(gate, baseline):
    kinds = gate.get("requiredEvidenceKinds", [])
    members = gate.get("members", [])
    waivers = set(baseline.get("waiverRefs", []))
    result = dict(gateRef=gate["id"], kind=gate.get("kind"), required=gate.get("required", True),
                  ip=gate.get("scope", {}).get("ip"), profile=gate.get("scope", {}).get("profile"),
                  ownerRef=gate.get("ownerRef"), memberRefs=[m["id"] for m in members],
                  blockingRefs=[], riskRefs=[], evidenceRefs=[], acceptedRiskRefs=[])
    blocking = result["blockingRefs"]
    scope_profile = gate.get("scope", {}).get("profile")
    member_ids = [m.get("id") for m in members]
    if (not scope_profile or scope_profile not in baseline.get("profileRefs", [])
            or any(not isinstance(i, str) or not i for i in member_ids)
            or len(set(member_ids)) != len(member_ids)):
        return dict(result, status="incomplete", numerator=None, denominator=None, unapprovedRefs=[],
                    memberStates={}, reason="profile scope or member identity invalid")
    has_current_failure = any(_member_state(m, kinds, dict(baseline, profileRefs=[scope_profile]))[0] == "fail"
                              for m in members if m.get("approved"))
    if gate.get("na") and not has_current_failure:
        na = gate["na"]
        ok = (_nonblank(na.get("reason")) and
              _na_approved(gate["id"], na.get("approvalRef"), na.get("approval"), baseline, typed=True))
        result.update(status="NA" if ok else "incomplete", numerator=None, denominator=None,
                      unapprovedRefs=[], memberStates={},
                      reason="NA承認済み" if ok else "NAの承認根拠が不足")
        if not ok:
            blocking.append(gate["id"])
        return result
    approved = [m for m in members if m.get("approved")]
    unapproved = [m["id"] for m in members if not m.get("approved")]
    passed = 0
    states = {}
    for m in approved:
        state, detail = _member_state(m, kinds, dict(baseline, profileRefs=[scope_profile]))
        states[m["id"]] = detail
        result["evidenceRefs"] += [e["ref"] for e in m.get("evidence", []) if e.get("ref")]
        if state == "pass":
            passed += 1
        else:
            blocking.append(m["id"])
            result["riskRefs"].append(m["id"])
            if state == "fail" and m.get("waiverRef") in waivers:
                result["acceptedRiskRefs"].append(m["id"])
    result.update(numerator=passed, denominator=len(approved), memberStates=states,
                  unapprovedRefs=unapproved)
    threshold = gate.get("criterion", {}).get("threshold")
    failed = any(d == "fail" for st in states.values() for d in st.values())
    if failed:
        status, reason = "fail", "必須証跡のFAILあり"
    elif unapproved:
        status, reason = "incomplete", "未承認の分母あり"
    elif not approved:
        status, reason = "incomplete", "分母が空"
    elif not _num(threshold) or not 0 <= threshold <= 1:
        status, reason = "incomplete", "閾値が未定義 (unknown)"
    elif (gate.get("stage") == "checkpoint" or gate.get("kind") == "checkpoint") and passed != len(approved):
        status, reason = "incomplete", "必須checkpointの現行証跡が不足"
    elif passed / len(approved) < threshold:
        status, reason = "incomplete", "未評価・古い・欠落の証跡あり"
    else:
        status, reason = "pass", "閾値を満たす"
    result.update(status=status, reason=reason)
    return result


def evaluate_gate(gate, checkpoints_or_baseline, baseline=None, denominator_approved=True):
    """Evaluate registered members, or a supplied set of scoped checkpoint results."""
    if baseline is None:
        return _evaluate_members_gate(gate, checkpoints_or_baseline)
    checkpoints = checkpoints_or_baseline
    ids = [c.get("id") for c in checkpoints]
    valid_ids = all(isinstance(i, str) and i for i in ids) and len(set(ids)) == len(ids)
    usable = [c for c in checkpoints if not c.get("demo")
              and c.get("snapshotId") == baseline.get("snapshotId")
              and c.get("profile") in (baseline.get("profileRefs") or [])
              and c.get("status") in ("pass", "fail")] if valid_ids else []
    failed = any(c["status"] == "fail" for c in usable)
    complete = bool(denominator_approved and checkpoints and len(usable) == len(checkpoints))
    return dict(gateRef=gate["id"], status="fail" if failed else "pass" if complete else "incomplete",
                memberRefs=[c["id"] for c in usable],
                blockingRefs=[c.get("id") for c in checkpoints if c not in usable or c.get("status") == "fail"],
                riskRefs=list(baseline.get("waiverRefs") or []) if failed else [],
                evidenceRefs=[c["evidenceRef"] for c in usable if c.get("evidenceRef")],
                reason="required checkpoint failure" if failed else "" if complete else "incomplete checkpoint scope")


def signoff_currency(previous, current):
    return "current" if baseline_digest(previous) == baseline_digest(current) else "history"


def navigate_gate(ref, target, gate_results):
    """Resolve both directions from supplied gate results, with no global navigation state."""
    out = set()
    for row in gate_results:
        gate = row.get("gateRef")
        links = {"gate": [gate], "obligation": row.get("memberRefs", []),
                 "evidence": row.get("evidenceRefs", []), "risk": row.get("riskRefs", [])}
        if ref in (v for values in links.values() for v in values):
            out.update(v for v in links.get(target, []) if v and v != ref)
    return sorted(out)


def evaluate_gates(baseline, gates):
    results = [evaluate_gate(g, baseline) for g in gates]
    blockers = [r for r in results if r["required"] and r["status"] in ("fail", "incomplete")]
    ids = [r["gateRef"] for r in results]
    duplicate = len(set(ids)) != len(ids)
    baseline_valid = not validate("SignoffBaseline", baseline)
    overall = ("fail" if any(r["status"] == "fail" for r in blockers)
               else "incomplete" if duplicate or not baseline_valid
               else "incomplete" if blockers or not any(r["required"] for r in results) else "pass")
    return dict(baselineDigest=digest(baseline), overall=overall, gates=results,
                gateResultDigest=digest(results))


def gate_table(evaluation):
    """Rows by IP/profile; unknown values stay None rather than defaulting."""
    rows = []
    for r in evaluation["gates"]:
        rows.append(dict(ip=r["ip"], profile=r["profile"], gateRef=r["gateRef"], status=r["status"],
                         ratio=None if r["denominator"] is None else f'{r["numerator"]}/{r["denominator"]}',
                         unmet=list(r["blockingRefs"]), evidenceRefs=list(r["evidenceRefs"]),
                         ownerRef=r["ownerRef"], riskRefs=list(r["riskRefs"]), reason=r["reason"]))
    return sorted(rows, key=lambda x: (x["ip"] or "", x["profile"] or "", x["gateRef"]))


def drill_down(gate, gate_result):
    """gate -> obligation -> checkpoint -> source/code/evidence; missing links are explicit."""
    out = []
    for m in gate.get("members", []):
        out.append(dict(obligationRef=m["id"], checkpointRef=m.get("checkpointRef"),
                        sourceAnchor=m.get("sourceAnchor"), codeRef=m.get("codeRef"),
                        evidenceRefs=[e.get("ref") for e in m.get("evidence", [])],
                        missing=[k for k in ("checkpointRef", "sourceAnchor", "codeRef") if not m.get(k)],
                        state=gate_result.get("memberStates", {}).get(m["id"])))
    return out


def classify_decisions(decisions, evaluation):
    """Decisions bound to a different baseline/gate result stay as history, never current."""
    current, history = [], []
    for d in decisions:
        match = (d.get("baselineDigest") == evaluation["baselineDigest"]
                 and d.get("gateResultDigest") == evaluation["gateResultDigest"])
        (current if match else history).append(
            dict(d, current=match, supersededBy=None if match else evaluation["baselineDigest"]))
    return current, history


def _valid_approval(decision):
    return (decision.get("decision") == "approve"
            and _nonblank(decision.get("actorRef"))
            and _nonblank(decision.get("reason"))
            and not validate("ReviewDecision", decision))


def export(baseline, gates, decisions, evidence_records, scope_approval=None):
    ev = evaluate_gates(baseline, gates)
    current, history = classify_decisions(decisions, ev)
    unresolved = [dict(gateRef=r["gateRef"], status=r["status"], blockingRefs=r["blockingRefs"],
                       unapprovedRefs=r.get("unapprovedRefs", []), reason=r["reason"])
                  for r in ev["gates"] if r["status"] in ("fail", "incomplete")]
    # Classification adds display fields, which are outside the decision contract.
    approved = [d for d in current if _valid_approval(
        {k: v for k, v in d.items() if k not in ("current", "supersededBy")})]
    audit = [f for rec in evidence_records for f in validate_evidence(rec)]
    used = {ref for r in ev["gates"] if r["required"] and r["status"] != "NA"
            for ref in r["evidenceRefs"]}
    by_id = {}
    for rec in evidence_records:
        if isinstance(rec, dict):
            by_id.setdefault(rec.get("evidenceId"), []).append(rec)
    for ref in sorted(used):
        records = by_id.get(ref, [])
        if len(records) != 1:
            audit.append(_f("EVIDENCE_AUDIT_MISSING_OR_DUPLICATE", "EvidenceAuditRecord", ref))
            continue
        rec = records[0]
        if (rec.get("inputSnapshotId") != baseline.get("snapshotId")
                or rec.get("origin") != "real_tool" or rec.get("applicability") != "applicable"
                or rec.get("result") != "pass"):
            audit.append(_f("EVIDENCE_AUDIT_NOT_CURRENT_PASS", "EvidenceAuditRecord", ref))
    audited = bool(used) and not audit
    # A table may be useful with a partial set of gates. Signing off requires
    # every required stage and approval of this exact baseline's scope.
    stages = {g.get("stage") for g in gates if g.get("required", True)}
    missing_stages = [stage for stage in STAGES[:-1] if stage not in stages]
    unknown_stages = [g.get("id") for g in gates if g.get("stage") not in STAGES[:-1]]
    scope_current = (isinstance(scope_approval, dict)
                     and scope_approval.get("baselineDigest") == ev["baselineDigest"]
                     and _nonblank(scope_approval.get("actorRef"))
                     and scope_approval.get("actorType") == "human"
                     and scope_approval.get("decision") == "approve")
    conflicting = any(d.get("decision") != "approve" for d in current)
    return dict(baselineDigest=ev["baselineDigest"], baseline=baseline,
                aggregationPolicyRefs=baseline.get("aggregationPolicyRefs", []),
                overall=ev["overall"], signedOff=ev["overall"] == "pass" and bool(approved) and audited
                and not missing_stages and not unknown_stages and scope_current and not conflicting,
                missingStages=missing_stages, unknownStageGateRefs=unknown_stages, scopeApprovalCurrent=scope_current,
                gates=ev["gates"], gateResultDigest=ev["gateResultDigest"],
                unresolved=unresolved, approvals=current, approvalHistory=history, auditFindings=audit)


def evaluate(signoff_or_baseline, gates=None):
    """evaluate(signoff) -> stage-ordered verdict; evaluate(baseline, gates) -> gate table evaluation."""
    if gates is None:
        return evaluate_stages(signoff_or_baseline)
    return evaluate_gates(signoff_or_baseline, gates)
