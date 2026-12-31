"""Defect history linking (docs/defect-knowledge-regression-contract.md, EXT-132 candidate). Pure functions over
plain dicts; no execution, no AI. Pre-fix FAIL and post-fix PASS stay separate runs; unrun/stale/timeout are
never PASS; nothing is auto-approved or marked independently accepted."""

ORIGINS = ("simulation", "formal", "emulation", "silicon", "review", "synthetic", "other")
REAL_ORIGINS = ("simulation", "formal", "emulation", "silicon")
UNJUDGED = "unjudged"
VERSION_KEYS = ("snapshotId", "profileId", "ipReleaseRef", "instanceRef")
LIFECYCLES = ("open", "triage", "investigating", "fix_proposed", "fix_verified", "closed",
              "reopened", "dismissed", "duplicate")
LAYERS = ("spec", "architecture", "rtl", "cdc", "rdc", "clock", "power", "physical", "fw", "testbench",
          "checker", "constraint", "integration", "tool", "other", "unknown")
DUPLICATE_RELATIONS = ("same_defect_candidate", "related_mechanism", "similar_symptom", "independent", "unknown")


def _require(rec, keys, what):
    if not isinstance(rec, dict):
        raise ValueError("%s must be a dict" % what)
    missing = [k for k in keys if not rec.get(k)]
    if missing:
        raise ValueError("%s missing: %s" % (what, ", ".join(missing)))


def register_defect(rec):
    _require(rec, ("id", "revision", "projectRef", "title", "lifecycle"), "defect")
    if rec["lifecycle"] not in LIFECYCLES:
        raise ValueError("unknown lifecycle: %r" % (rec["lifecycle"],))
    refs = {k: list(rec.get(k) or ()) for k in ("occurrenceRefs", "causeRefs", "escapeRefs", "actionRefs",
                                                 "relatedDefectRefs", "reviewRefs")}
    return dict(id=rec["id"], revision=rec["revision"], projectRef=rec["projectRef"], title=rec["title"],
                classification=rec.get("classification"), severity=rec.get("severity"), owner=rec.get("owner"),
                lifecycle=rec["lifecycle"], **refs)


def register_cause(rec):
    _require(rec, ("id", "defectRef", "layer"), "cause")
    if rec["layer"] not in LAYERS:
        raise ValueError("unknown layer: %r" % (rec["layer"],))
    refs = {k: list(rec.get(k) or ()) for k in ("conditionRefs", "evidenceRefs", "counterEvidenceRefs",
                                                 "missingEvidenceRefs")}
    return dict(id=rec["id"], defectRef=rec["defectRef"], layer=rec["layer"], mechanismRef=rec.get("mechanismRef"),
                state=rec.get("state"), reviewRef=rec.get("reviewRef"), **refs)


def register_escape(rec):
    _require(rec, ("id", "defectRef", "cause"), "escape")
    return dict(id=rec["id"], defectRef=rec["defectRef"], cause=rec["cause"],
                evidenceRefs=list(rec.get("evidenceRefs") or ()))


def register_duplicate(rec):
    _require(rec, ("leftRef", "rightRef", "relation"), "duplicate proposal")
    if rec["relation"] not in DUPLICATE_RELATIONS:
        raise ValueError("unknown relation: %r" % (rec["relation"],))
    if rec["leftRef"] == rec["rightRef"]:
        raise ValueError("duplicate proposal must reference two different records")
    return dict(leftRef=rec["leftRef"], rightRef=rec["rightRef"], relation=rec["relation"],
                matchedEvidenceRefs=list(rec.get("matchedEvidenceRefs") or ()),
                conflictingEvidenceRefs=list(rec.get("conflictingEvidenceRefs") or ()),
                reason=rec.get("reason"), reviewRef=rec.get("reviewRef"), approved=False)


def register_occurrence(defect_ref, occ):
    """Reproduction is verified only for a real (non-synthetic) run with manifest, complete version and failure signature."""
    origin = occ.get("origin", "other")
    if origin not in ORIGINS:
        raise ValueError("unknown origin: %r" % (origin,))
    version = {k: occ.get(k) for k in VERSION_KEYS}
    verified = origin in REAL_ORIGINS and all(
        occ.get(k) for k in ("runRef", "manifestRef", "failureSignatureRef", *VERSION_KEYS))
    return dict(defectRef=defect_ref, id=occ.get("id"), origin=origin, version=version, runRef=occ.get("runRef"),
                manifestRef=occ.get("manifestRef"), checkpointRef=occ.get("checkpointRef"),
                failureSignatureRef=occ.get("failureSignatureRef"),
                firstObservedMismatchRef=occ.get("firstObservedMismatchRef"),
                originalTraceRef=occ.get("originalTraceRef"), minimizedTraceRef=occ.get("minimizedTraceRef"),
                sourceRefs=list(occ.get("sourceRefs") or ()),
                reproduction="verified" if verified else "unverified", synthetic=origin == "synthetic")


def judge_run(run, current):
    """pass/fail only when executed, finished, non-synthetic and for the current version; else unjudged/stale."""
    if not run:
        return dict(result=UNJUDGED, reason="run_missing")
    if not all(current.get(k) for k in VERSION_KEYS):
        return dict(result=UNJUDGED, reason="current_scope_missing")
    if not run.get("runId"):
        return dict(result=UNJUDGED, reason="run_identity_missing")
    status = run.get("status")
    if status not in ("pass", "fail"):
        return dict(result=UNJUDGED, reason="status_" + str(status or "not_run"))
    if run.get("provenance") not in REAL_ORIGINS:
        return dict(result=UNJUDGED, reason="unconfirmed_run_origin")
    if run.get("terminated") is not True or not all(run.get(k) for k in
            ("manifestRef", "manifestDigest", "logRef", "logDigest")):
        return dict(result=UNJUDGED, reason="run_evidence_incomplete")
    for k in VERSION_KEYS:
        if run.get(k) != current[k]:
            return dict(result="stale", reason=k + "_mismatch")
    return dict(result=status, reason="executed")


def link_regression(defect_ref, fail_run, pass_run, current, kind, basis_refs=(), command=None, *, baseline=None):
    """Link a defect to a before-fix FAIL run and an after-fix PASS run kept as separate records.
    A missing basis or a shared run leaves the link unjudged."""
    before_scope = current if baseline is None else baseline
    before, after = judge_run(fail_run, before_scope), judge_run(pass_run, current)
    fid, pid = (fail_run or {}).get("runId"), (pass_run or {}).get("runId")
    if baseline is None or not all(baseline.get(k) for k in VERSION_KEYS):
        state, reason = UNJUDGED, "baseline_missing"
    elif all(baseline.get(k) == current.get(k) for k in ("snapshotId", "ipReleaseRef")):
        state, reason = UNJUDGED, "no_fix_version_change"
    elif any(baseline.get(k) != current.get(k) for k in ("profileId", "instanceRef")):
        state, reason = UNJUDGED, "baseline_scope_mismatch"
    elif fid and fid == pid:
        state, reason = UNJUDGED, "same_run_for_before_and_after"
    elif not basis_refs:
        state, reason = UNJUDGED, "basis_missing"
    elif not all((fail_run or {}).get(k) and (fail_run or {}).get(k) == (pass_run or {}).get(k)
                 for k in ("caseRef", "caseRevision", "stimulusDigest", "expectationDigest", "failureSignatureRef", "rootCauseRef")):
        state, reason = UNJUDGED, "reproduction_identity_unconfirmed"
    elif not (pass_run or {}).get("fixRef") or pass_run["fixRef"] not in basis_refs or not (
            fail_run or {}).get("rootCauseEvidenceRef") or not (pass_run or {}).get("rootCauseEvidenceRef"):
        state, reason = UNJUDGED, "fix_or_cause_evidence_missing"
    elif not all((r or {}).get(k) for r in (fail_run, pass_run) for k in ("manifestRef", "logRef")):
        state, reason = UNJUDGED, "run_evidence_missing"
    elif fail_run["logRef"] == pass_run["logRef"] or (
            fail_run.get("logDigest") and fail_run.get("logDigest") == pass_run.get("logDigest")):
        state, reason = UNJUDGED, "same_log_for_before_and_after"
    elif before["result"] == "fail" and after["result"] == "pass":
        state, reason = "reproduced_and_fixed", "fail_then_pass"
    elif UNJUDGED in (before["result"], after["result"]):
        state, reason = UNJUDGED, "before:%s;after:%s" % (before["reason"], after["reason"])
    elif "stale" in (before["result"], after["result"]):
        state, reason = "stale", "before:%s;after:%s" % (before["reason"], after["reason"])
    elif before["result"] == "pass":
        state, reason = "not_reproduced", "pre_fix_run_passed"
    else:
        state, reason = "fix_not_confirmed", "post_fix_run_failed"
    return dict(defectRef=defect_ref, kind=kind, basisRefs=list(basis_refs), command=command, state=state,
                reason=reason, before=dict(before, runRef=fid, version=dict(before_scope),
                                          manifestRef=(fail_run or {}).get("manifestRef"),
                                          logRef=(fail_run or {}).get("logRef"),
                                          logDigest=(fail_run or {}).get("logDigest")),
                after=dict(after, runRef=pid, version=dict(current),
                           manifestRef=(pass_run or {}).get("manifestRef"), logRef=(pass_run or {}).get("logRef"),
                           logDigest=(pass_run or {}).get("logDigest")),
                reviewState="candidate", independentlyAccepted=False)


def evaluate_controls(controls, current):
    """Normal control must pass; abnormal control must fail; unsupported must be declared so.
    Confirmed range and remaining items are returned separately; never claims independent acceptance."""
    confirmed, remaining = [], []
    for c in controls:
        role, run = c.get("role"), c.get("run")
        if role not in ("normal", "abnormal", "unsupported"):
            raise ValueError("unknown control role: %r" % (role,))
        if role == "unsupported":
            ok = bool(run and run.get("status") == "unsupported")
            j = dict(result="unsupported" if ok else UNJUDGED, reason="declared_unsupported" if ok else "not_declared")
        else:
            j = judge_run(run, current)
            ok = j["result"] == ("pass" if role == "normal" else "fail")
        (confirmed if ok else remaining).append(dict(id=c.get("id"), role=role, result=j["result"], reason=j["reason"]))
    return dict(confirmed=confirmed, remaining=remaining, independentlyAccepted=False)
