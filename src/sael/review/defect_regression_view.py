"""Project versioned defect reproduction links without changing defect state."""
from .defect_history import link_regression, register_occurrence


def build_regression_review(defect, occurrence, before, after, baseline, current, case, fix):
    if not isinstance(defect, dict) or not defect.get("id"):
        raise ValueError("defect identity required")
    occurrence = occurrence or {}
    registered = register_occurrence(defect["id"], occurrence)
    reasons = []
    if registered["reproduction"] != "verified":
        reasons.append("occurrence reproduction evidence unverified")
    if occurrence.get("defectRef") != defect["id"]:
        reasons.append("occurrence does not reference this defect")
    if not case or not case.get("id") or not case.get("revision"):
        reasons.append("versioned reproduction case missing")
    if not fix or not fix.get("id") or not fix.get("sourceRefs"):
        reasons.append("fix evidence missing")
    for label, run, scope in (("before", before, baseline), ("after", after, current)):
        if not run or not scope:
            reasons.append(label + " run or scope missing")
            continue
        if not all(scope.get(k) for k in ("snapshotId", "profileId", "ipReleaseRef", "instanceRef")):
            reasons.append(label + " scope incomplete")
        if not case or run.get("caseRef") != case.get("id") or run.get("caseRevision") != case.get("revision"):
            reasons.append(label + " reproduction case mismatch")
        if not occurrence.get("checkpointRef") or run.get("checkpointRef") != occurrence.get("checkpointRef"):
            reasons.append(label + " checkpoint mismatch")
    if not before or not occurrence.get("failureSignatureRef") or before.get("failureSignatureRef") != occurrence.get("failureSignatureRef"):
        reasons.append("failure signature mismatch")
    if before and any(before.get(k) != occurrence.get(k) for k in ("snapshotId", "profileId", "ipReleaseRef", "instanceRef")):
        reasons.append("occurrence version mismatch")
    if before and before.get("runId") != occurrence.get("runRef"):
        reasons.append("occurrence run mismatch")
    if after and (not fix or after.get("fixRef") != fix.get("id")):
        reasons.append("post-fix run does not reference fix")
    link = None
    if not reasons:
        link = link_regression(defect["id"], before, after, current, fix.get("kind", "other"),
                               (fix["id"],), baseline=baseline)
    return dict(defectRef=defect["id"], occurrence=registered, case=case, fix=fix,
                beforeRun=before, afterRun=after, link=link,
                state=link["state"] if link else "unjudged", reasons=reasons,
                independentlyAccepted=False, approval="not_applied")
