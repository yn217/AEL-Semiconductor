"""RequirementGate / AcceptanceEvidence rules (docs/100 section 8.2) and ReleaseDecision
for the proposed docs/100 section 8.5 contract."""
import hashlib
import json
import re
from datetime import datetime
from release_gate import scope_digest, identified_human_approval


STATUSES = ("pass", "fail", "incomplete", "not_run", "NA", "stale")
APPLICABILITIES = ("required", "NA", "not_applicable")
RESULTS = {"pass", "fail"}
ARTIFACT_KINDS = {"screenshot", "json_expectation", "execution_log", "test_spec"}
EVIDENCE_FIELDS = ("testId", "commit", "fixtureDigest", "environment", "command", "expected", "actual", "result")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_evidence(evidence):
    """Return problems that prevent the record from counting as an actual result."""
    if not isinstance(evidence, dict):
        return ["evidence is not an object"]
    problems = [f"missing {name}" for name in EVIDENCE_FIELDS if not _text(evidence.get(name))]
    if evidence.get("provenance") != "execution":
        problems.append("evidence is not an execution record")
    if evidence.get("freshness") == "stale":
        problems.append("evidence is stale")
    if evidence.get("synthetic") is True or evidence.get("demo") is True:
        problems.append("synthetic or demo evidence cannot satisfy a requirement")
    if _text(evidence.get("result")) and evidence["result"] not in RESULTS:
        problems.append("result is not pass/fail")
    if evidence.get("result") == "pass" and evidence.get("expected") != evidence.get("actual"):
        problems.append("passing evidence contradicts expected and actual")
    if evidence.get("reviewRef") is not None and not _text(evidence.get("reviewRef")):
        problems.append("reviewRef is empty")
    refs = evidence.get("artifactRefs")
    if not isinstance(refs, list) or not refs:
        problems.append("missing artifactRefs")
        return problems
    valid = True
    seen_refs = set()
    for ref in refs:
        if (not isinstance(ref, dict) or not _text(ref.get("ref"))
                or not isinstance(ref.get("kind"), str) or ref["kind"] not in ARTIFACT_KINDS):
            valid = False
            problems.append("artifact needs ref and kind screenshot/json_expectation/execution_log/test_spec")
        elif ref["ref"] in seen_refs:
            valid = False
            problems.append("duplicate artifact reference")
        else:
            seen_refs.add(ref["ref"])
    if valid and not any(r["kind"] == "execution_log" for r in refs):
        problems.append("no execution_log artifact; screenshot, JSON expectation and test spec are not execution records")
    return problems


def _result(gate, status, reason, diagnostics=()):
    return {"requirementId": gate.get("requirementId") if isinstance(gate, dict) else None, "status": status,
            "blockingReason": reason, "diagnostics": list(diagnostics)}


def evaluate_gate(gate, evidence_by_ref, commit, fixture_digest, approvals=None, *, profile_id=None, snapshot_id=None):
    """Derive a gate status from evidence. Unjudgeable input returns status 'unknown', never pass.

    evidence_by_ref: {evidenceRef: AcceptanceEvidence}. approvals: {approvalRef: human approval record}.
    """
    if not isinstance(gate, dict):
        return _result({}, "unknown", "gate is not an object")
    if not _text(commit) or not _text(fixture_digest):
        return _result(gate, "unknown", "current commit and fixture digest are required")
    if profile_id is not None and not _text(profile_id):
        return _result(gate, "unknown", "current profile is undefined")
    if snapshot_id is not None and not _text(snapshot_id):
        return _result(gate, "unknown", "current snapshot is undefined")
    for key, supplied in (("profileId", profile_id), ("snapshotId", snapshot_id)):
        if key in gate and (not _text(gate[key]) or supplied is not None and gate[key] != supplied):
            return _result(gate, "unknown", f"gate {key} does not match current context")
    profile_id = profile_id or gate.get("profileId")
    snapshot_id = snapshot_id or gate.get("snapshotId")
    if not isinstance(evidence_by_ref, dict):
        return _result(gate, "unknown", "evidence index is not an object")
    if approvals is not None and not isinstance(approvals, dict):
        return _result(gate, "unknown", "approval index is not an object")
    missing = [f for f in ("requirementId", "acceptanceId", "devTaskId", "stage") if not _text(gate.get(f))]
    if missing:
        return _result(gate, "unknown", "missing " + ",".join(missing))
    declared = gate.get("status")
    if declared not in STATUSES:
        return _result(gate, "unknown", f"status {declared!r} is not one of {'/'.join(STATUSES)}")
    applicability = gate.get("applicability")
    if applicability not in APPLICABILITIES:
        return _result(gate, "unknown", f"applicability {applicability!r} is not one of {'/'.join(APPLICABILITIES)}")
    refs_field = gate.get("evidenceRefs")
    if refs_field is not None and (not isinstance(refs_field, list) or any(not isinstance(r, str) for r in refs_field)):
        return _result(gate, "unknown", "evidenceRefs must be a list of strings")
    if isinstance(refs_field, list) and (any(not r.strip() for r in refs_field)
                                       or len(set(refs_field)) != len(refs_field)):
        return _result(gate, "unknown", "evidenceRefs must be unique non-empty strings")
    if gate.get("blockingReason") is not None and not isinstance(gate.get("blockingReason"), str):
        return _result(gate, "unknown", "blockingReason must be a string")
    if declared == "NA" or applicability in ("NA", "not_applicable"):
        approval = (approvals or {}).get(gate.get("naApprovalRef"))
        binding = ("requirementId", "acceptanceId", "devTaskId", "stage")
        if (declared != "NA" or applicability not in ("NA", "not_applicable")
                or not identified_human_approval(approval)
                or not _text(approval.get("rationale"))
                or approval.get("commit") != commit or approval.get("fixtureDigest") != fixture_digest
                or any(approval.get(field) != gate.get(field) for field in binding)
                or (profile_id is not None and approval.get("profileId") != profile_id)
                or (snapshot_id is not None and approval.get("snapshotId") != snapshot_id)):
            return _result(gate, "unknown", "NA requires current, identified human approval and rationale")
        return _result(gate, "NA", None)
    refs = gate.get("evidenceRefs")
    if not isinstance(refs, list) or not refs:
        return _result(gate, "not_run", gate.get("blockingReason") or "no evidence recorded")
    records, diagnostics = [], []
    for ref in refs:
        record = evidence_by_ref.get(ref)
        if record is None:
            diagnostics.append(f"{ref}: evidence not found")
            continue
        problems = validate_evidence(record)
        if problems:
            diagnostics.extend(f"{ref}: {p}" for p in problems)
            continue
        records.append((ref, record))
    if not records:
        return _result(gate, "incomplete", "no usable execution evidence", diagnostics)
    for ref, record in records:
        if record["commit"] != commit or record["fixtureDigest"] != fixture_digest:
            return _result(gate, "stale", f"{ref} was recorded for another commit or fixture", diagnostics)
        if profile_id is not None and record.get("profileId") != profile_id:
            return _result(gate, "stale", f"{ref} has a different or unknown profile", diagnostics)
        if snapshot_id is not None and record.get("snapshotId") != snapshot_id:
            return _result(gate, "stale", f"{ref} has a different or unknown snapshot", diagnostics)
        for field in ("requirementId", "acceptanceId", "devTaskId", "stage"):
            if field in record and record[field] != gate[field]:
                return _result(gate, "stale", f"{ref} belongs to another {field}", diagnostics)
    if any(r["result"] == "fail" for _, r in records):
        return _result(gate, "fail", "recorded execution failed", diagnostics)
    if diagnostics:
        return _result(gate, "incomplete", "some evidence references are unusable", diagnostics)
    if declared != "pass":
        return _result(gate, "incomplete", f"declared status {declared} disagrees with passing evidence", diagnostics)
    return _result(gate, "pass", None)


# --- ReleaseDecision (docs/100 section 8.5) ---
# The Core only produces not_ready / ready_for_review. approved and rejected are
# recorded solely from an explicit, identified human action. History is append-only.

DECISIONS = ("not_ready", "ready_for_review", "unknown", "approved", "rejected")
_UNSET = object()


def gate_digest(gate_result):
    """Digest of the gate outcome so a changed result invalidates old decisions."""
    if (not isinstance(gate_result, dict) or not isinstance(gate_result.get("blockers"), list)
            or any(not isinstance(b, dict) or not _text(b.get("code")) or not _text(b.get("target"))
                   for b in gate_result["blockers"])):
        raise ValueError("Invalid gate blockers")
    payload = {"decision": gate_result.get("decision"), "evidenceDigest": gate_result.get("evidenceDigest"),
               "scopeDigest": gate_result.get("scopeDigest"),
               "blockers": sorted((str(b.get("code")), str(b.get("target"))) for b in gate_result.get("blockers", []))}
    return hashlib.sha256(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf8")).hexdigest()


def _refs(values, name):
    if not isinstance(values, list) or any(not _text(v) or v != v.strip() for v in values) or len(set(values)) != len(values):
        raise ValueError(f"{name} must be a list of unique non-empty strings")
    return sorted(values)


def _time(value):
    match = (re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-](\d\d):(\d\d))", value)
             if isinstance(value, str) else None)
    if not match:
        raise ValueError("decidedAt must be an ISO 8601 timestamp with offset")
    try:
        datetime.strptime(match.group(1), "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        raise ValueError("decidedAt is not a valid date/time")
    if match.group(4) and (int(match.group(4)) > 23 or int(match.group(5)) > 59):
        raise ValueError("decidedAt has an invalid offset")
    return value


def compute_decision(scope, gate_result, decided_at, risk_refs=_UNSET):
    """Core-derived decision: never approved or rejected."""
    if (not isinstance(gate_result, dict) or gate_result.get("decision") not in ("not_ready", "ready_for_review", "unknown")
            or not isinstance(gate_result.get("blockers"), list)):
        raise ValueError("Unrecognized gate result")
    if not isinstance(scope, dict):
        raise ValueError("Invalid release scope")
    blockers = gate_result["blockers"]
    gate_digest(gate_result)  # Validate blocker records before using them.
    if gate_result["decision"] == "ready_for_review" and blockers:
        raise ValueError("Inconsistent gate result")
    unresolved = sorted({f"{b.get('code')}:{b.get('target')}" for b in blockers})
    decision = gate_result["decision"]
    if gate_result.get("scopeDigest") != scope_digest(scope):
        decision = "not_ready"
        unresolved = sorted(set(unresolved) | {"GATE_SCOPE_MISMATCH:scope"})
    return {"scopeDigest": scope_digest(scope), "gateDigest": gate_digest(gate_result),
            "decision": decision, "reviewerRefs": [],
            "unresolvedRefs": unresolved, "riskRefs": _refs([] if risk_refs is _UNSET else risk_refs, "riskRefs"),
            "decidedAt": _time(decided_at)}


def current(history):
    if not isinstance(history, list):
        raise ValueError("Invalid decision history")
    previous = None
    for row in history:
        if (not isinstance(row, dict) or row.get("decision") not in DECISIONS
                or any(not isinstance(row.get(k), str) or not re.fullmatch(r"[a-f0-9]{64}", row[k])
                       for k in ("scopeDigest", "gateDigest"))):
            raise ValueError("Invalid decision history entry")
        _time(row.get("decidedAt"))
        reviewers = _refs(row.get("reviewerRefs"), "reviewerRefs")
        risks = _refs(row.get("riskRefs"), "riskRefs")
        _refs(row.get("unresolvedRefs"), "unresolvedRefs")
        final = row["decision"] in ("approved", "rejected")
        if bool(reviewers) != final:
            raise ValueError("Invalid decision reviewers")
        if final and (previous is None or any(previous[k] != row[k] for k in ("scopeDigest", "gateDigest"))
                      or _refs(previous["riskRefs"], "riskRefs") != risks
                      or _refs(previous["unresolvedRefs"], "unresolvedRefs") != _refs(row["unresolvedRefs"], "unresolvedRefs")
                      or previous["decision"] in ("approved", "rejected")
                      or row["decision"] == "approved" and previous["decision"] != "ready_for_review"):
            raise ValueError("Invalid final decision transition")
        previous = row
    return history[-1] if history else None


def recompute(history, scope, gate_result, decided_at, risk_refs=_UNSET):
    """Return a new history. A version change appends a fresh Core decision;
    earlier entries (including an approval) are kept unchanged but no longer current."""
    last = current(history)
    if risk_refs is _UNSET and last:
        risk_refs = last["riskRefs"]
    new = compute_decision(scope, gate_result, decided_at, risk_refs)
    if (last and last["scopeDigest"] == new["scopeDigest"] and last["gateDigest"] == new["gateDigest"]
            and last["riskRefs"] == new["riskRefs"]
            and last["decision"] in ("approved", "rejected")):
        return list(history)
    if last and all(last[k] == new[k] for k in ("scopeDigest", "gateDigest", "decision", "unresolvedRefs", "riskRefs")):
        return list(history)
    return list(history) + [new]


def record_human_decision(history, scope, gate_result, outcome, reviewer_record, decided_at, risk_refs=_UNSET):
    """Append approved/rejected from an explicit human action bound to the current digests."""
    if outcome not in ("approved", "rejected"):
        raise ValueError("outcome must be approved or rejected")
    history = recompute(history, scope, gate_result, decided_at, risk_refs)
    last = current(history)
    identified = (isinstance(reviewer_record, dict) and reviewer_record.get("provenance") == "human_approval"
                  and reviewer_record.get("reviewerType") == "human"
                  and reviewer_record.get("result") == outcome
                  and _text(reviewer_record.get("reviewerId"))
                  and reviewer_record["reviewerId"] == reviewer_record["reviewerId"].strip())
    if not identified:
        raise ValueError("An identified human reviewer action is required")
    if reviewer_record.get("scopeDigest") != last["scopeDigest"] or reviewer_record.get("gateDigest") != last["gateDigest"]:
        raise ValueError("Reviewer action is bound to a different scope or gate result")
    if _refs(reviewer_record.get("riskRefs", []), "reviewer riskRefs") != last["riskRefs"]:
        raise ValueError("Reviewer action is bound to different risks")
    if outcome == "approved" and last["decision"] != "ready_for_review":
        raise ValueError("Only a ready_for_review decision can be approved")
    if last["decision"] in ("approved", "rejected"):
        raise ValueError("Current decision is already final for these digests")
    return history + [dict(last, decision=outcome, reviewerRefs=[reviewer_record["reviewerId"]], decidedAt=_time(decided_at))]
