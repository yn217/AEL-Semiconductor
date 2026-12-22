"""Audit records for verification evidence (docs/verification-evidence-integration-detail.md, issue #40).

Structural validation only. Nothing is derived or defaulted: a missing or undefined value is reported, never read as
pass/applicable/implemented. Result, sign-off, origin (demo vs real tool) and applicability are separate fields.
"""

ORIGIN = ("demo", "real_tool")
APPLICABILITY = ("applicable", "not_applicable", "unknown")
RESULT = ("pass", "fail", "incomplete", "NA")
SIGNOFF = ("not_requested", "pending", "approved", "rejected")
IMPLEMENTATION = ("present", "absent", "unknown")
ACCEPTANCE = ("not_done", "done")

EVIDENCE_STR = ("evidenceId", "kind", "inputSnapshotId", "inputDigest", "tool", "toolVersion")
TRACE_STR = ("specFile", "requirementId", "targetCommit")


def _f(code, record_id, field=None, message=""):
    return dict(code=code, recordId=record_id, field=field, message=message)


def _bad_str(v):
    return not isinstance(v, str) or not v.strip()


def validate_evidence(rec):
    """EvidenceAuditRecord: input version, applicability with exclusion reason, origin, result and sign-off kept apart."""
    if not isinstance(rec, dict):
        return [_f("NOT_OBJECT", None)]
    rid = rec.get("evidenceId")
    out = []
    known = set(EVIDENCE_STR) | {"origin", "applicability", "exclusionReason", "result", "signoff", "signoffRef"}
    for k in sorted(known - {"exclusionReason", "signoffRef"}):
        if k not in rec:
            out.append(_f("MISSING_FIELD", rid, k))
    for k in rec:
        if k not in known:
            out.append(_f("UNKNOWN_FIELD", rid, k))
    for k in EVIDENCE_STR:
        if k in rec and _bad_str(rec[k]):
            out.append(_f("BAD_STRING", rid, k))
    for k, allowed in (("origin", ORIGIN), ("applicability", APPLICABILITY), ("result", RESULT), ("signoff", SIGNOFF)):
        if k in rec and (not isinstance(rec[k], str) or rec[k] not in allowed):
            out.append(_f("UNKNOWN_VALUE", rid, k, "must be one of %s" % ", ".join(allowed)))
    if rec.get("applicability") in ("not_applicable", "unknown") and _bad_str(rec.get("exclusionReason")):
        out.append(_f("EXCLUSION_REASON_REQUIRED", rid, "exclusionReason"))
    if rec.get("applicability") == "applicable" and rec.get("exclusionReason"):
        out.append(_f("EXCLUSION_REASON_ON_APPLICABLE", rid, "exclusionReason"))
    if rec.get("result") == "NA" and rec.get("applicability") != "not_applicable":
        out.append(_f("NA_NOT_EXCLUDED", rid, "result", "NA result requires applicability=not_applicable"))
    if rec.get("signoff") in ("approved", "rejected") and _bad_str(rec.get("signoffRef")):
        out.append(_f("SIGNOFF_REF_REQUIRED", rid, "signoffRef"))
    if rec.get("signoff") == "approved" and rec.get("origin") == "demo":
        out.append(_f("DEMO_SIGNOFF", rid, "signoff", "demo evidence cannot be signed off"))
    if rec.get("signoff") == "approved" and rec.get("result") != "pass":
        out.append(_f("SIGNOFF_WITHOUT_PASS", rid, "signoff", "result is not pass"))
    return out


def validate_trace_row(rec):
    """Correspondence: spec file/requirement ID, target commit, implementation, evidence, independent acceptance."""
    if not isinstance(rec, dict):
        return [_f("NOT_OBJECT", None)]
    rid = rec.get("requirementId")
    out = []
    known = set(TRACE_STR) | {"implementation", "evidenceRefs", "acceptance", "implementedBy", "acceptedBy"}
    for k in sorted(known - {"implementedBy", "acceptedBy"}):
        if k not in rec:
            out.append(_f("MISSING_FIELD", rid, k))
    for k in rec:
        if k not in known:
            out.append(_f("UNKNOWN_FIELD", rid, k))
    for k in TRACE_STR:
        if k in rec and _bad_str(rec[k]):
            out.append(_f("BAD_STRING", rid, k))
    for k, allowed in (("implementation", IMPLEMENTATION), ("acceptance", ACCEPTANCE)):
        if k in rec and (not isinstance(rec[k], str) or rec[k] not in allowed):
            out.append(_f("UNKNOWN_VALUE", rid, k, "must be one of %s" % ", ".join(allowed)))
    refs = rec.get("evidenceRefs")
    if "evidenceRefs" in rec and (not isinstance(refs, list) or any(_bad_str(r) for r in refs)
                                  or len(set(refs)) != len(refs)):
        out.append(_f("BAD_LIST", rid, "evidenceRefs"))
        refs = None
    if rec.get("implementation") == "present" and not refs:
        out.append(_f("IMPLEMENTATION_WITHOUT_EVIDENCE", rid, "evidenceRefs"))
    if rec.get("implementation") == "absent" and refs:
        out.append(_f("EVIDENCE_FOR_ABSENT_IMPLEMENTATION", rid, "evidenceRefs"))
    if rec.get("acceptance") == "done":
        if rec.get("implementation") != "present":
            out.append(_f("ACCEPTANCE_WITHOUT_IMPLEMENTATION", rid, "acceptance"))
        if _bad_str(rec.get("acceptedBy")):
            out.append(_f("ACCEPTOR_REQUIRED", rid, "acceptedBy"))
        elif rec.get("acceptedBy") == rec.get("implementedBy"):
            out.append(_f("ACCEPTANCE_NOT_INDEPENDENT", rid, "acceptedBy", "acceptor equals implementer"))
    return out


def check_trace_against_evidence(rows, evidence):
    """Every referenced evidence must exist; acceptance cannot rest on demo or inapplicable evidence."""
    by_id = {e.get("evidenceId"): e for e in evidence if isinstance(e, dict)}
    out = []
    for r in rows:
        rid = r.get("requirementId")
        for ref in r.get("evidenceRefs") or []:
            e = by_id.get(ref)
            if e is None:
                out.append(_f("UNDEFINED_EVIDENCE", rid, "evidenceRefs", str(ref)))
            elif r.get("acceptance") == "done":
                if e.get("origin") != "real_tool":
                    out.append(_f("ACCEPTANCE_ON_NON_REAL_EVIDENCE", rid, "evidenceRefs", str(ref)))
                if e.get("applicability") != "applicable":
                    out.append(_f("ACCEPTANCE_ON_EXCLUDED_EVIDENCE", rid, "evidenceRefs", str(ref)))
    return out
