"""Verification sign-off data types (docs/66 §9.1). CANDIDATE contract: schemas/verification-signoff-candidate.schema.json.

Structural validation only. No pass/fail is derived here, no digest algorithm or threshold is assumed, and a value the
spec does not define (status, decision, kind) is reported as `unknown` instead of being guessed or coerced.
"""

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
