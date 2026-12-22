"""RequirementGate / AcceptanceEvidence rules (docs/100 section 8.2). Pure functions, no I/O."""

STATUSES = ("pass", "fail", "incomplete", "not_run", "NA", "stale")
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
    if _text(evidence.get("result")) and evidence["result"] not in RESULTS:
        problems.append("result is not pass/fail")
    if evidence.get("reviewRef") is not None and not _text(evidence.get("reviewRef")):
        problems.append("reviewRef is empty")
    refs = evidence.get("artifactRefs")
    if not isinstance(refs, list) or not refs:
        problems.append("missing artifactRefs")
        return problems
    valid = True
    for ref in refs:
        if not isinstance(ref, dict) or not _text(ref.get("ref")) or ref.get("kind") not in ARTIFACT_KINDS:
            valid = False
            problems.append("artifact needs ref and kind screenshot/json_expectation/execution_log/test_spec")
    if valid and not any(r["kind"] == "execution_log" for r in refs):
        problems.append("no execution_log artifact; screenshot, JSON expectation and test spec are not execution records")
    return problems


def _result(gate, status, reason, diagnostics=()):
    return {"requirementId": gate.get("requirementId") if isinstance(gate, dict) else None, "status": status,
            "blockingReason": reason, "diagnostics": list(diagnostics)}


def evaluate_gate(gate, evidence_by_ref, commit, fixture_digest, approvals=None):
    """Derive a gate status from evidence. Unjudgeable input returns status 'unknown', never pass.

    evidence_by_ref: {evidenceRef: AcceptanceEvidence}. approvals: {approvalRef: record with approver, rationale}.
    """
    if not isinstance(gate, dict):
        return _result({}, "unknown", "gate is not an object")
    missing = [f for f in ("requirementId", "acceptanceId", "devTaskId", "stage") if not _text(gate.get(f))]
    if missing:
        return _result(gate, "unknown", "missing " + ",".join(missing))
    declared = gate.get("status")
    if declared not in STATUSES:
        return _result(gate, "unknown", f"status {declared!r} is not one of {'/'.join(STATUSES)}")
    if declared == "NA" or gate.get("applicability") in ("NA", "not_applicable"):
        approval = (approvals or {}).get(gate.get("naApprovalRef"))
        if declared != "NA" or not isinstance(approval, dict) or not _text(approval.get("approver")) \
                or not _text(approval.get("rationale")):
            return _result(gate, "unknown", "NA requires status NA, an approval with approver and a rationale")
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
    if any(r["result"] == "fail" for _, r in records):
        return _result(gate, "fail", "recorded execution failed", diagnostics)
    if diagnostics:
        return _result(gate, "incomplete", "some evidence references are unusable", diagnostics)
    if declared != "pass":
        return _result(gate, "incomplete", f"declared status {declared} disagrees with passing evidence", diagnostics)
    return _result(gate, "pass", None)
