"""Version-checked resolution of external selection messages (docs/95 sec. 8).

Pure and read-only: it never redraws a drawing or edits an artifact. A message
resolves only against the pinned snapshot/profile and the exact artifact digest.
"""

KINDS = ("diagram_element", "signal_slice", "time_range")


def _result(status, reason=None, **extra):
    return dict(status=status, reason=reason, **extra)


def resolve(message, pinned, artifacts, seen_tokens):
    """pinned={snapshotId,profileId}; artifacts[artifactId]={revisionDigest,
    elements:set, signals:{name:[ids]}, timeUnit, domains:{signal:domain}}.
    seen_tokens: set of correlation tokens this client already emitted/applied."""
    if not isinstance(message, dict):
        return _result("unsupported", "malformed")
    token = message.get("correlationToken")
    if not isinstance(token, str) or not token:
        return _result("unsupported", "correlation-token")
    if token in seen_tokens:
        return _result("rejected", "loop")
    if (message.get("snapshotId"), message.get("profileId")) != (pinned["snapshotId"], pinned["profileId"]):
        return _result("rejected", "foreign-snapshot-or-profile")
    kind, payload = message.get("selectionKind"), message.get("selectionPayload")
    ref = message.get("artifactRef")
    if kind not in KINDS or not isinstance(payload, dict) or not isinstance(ref, dict):
        return _result("unsupported", "kind")
    if not isinstance(ref.get("artifactId"), str) or not isinstance(ref.get("revisionDigest"), str):
        return _result("unsupported", "artifact-reference")
    artifact = artifacts.get(ref.get("artifactId"))
    if artifact is None:
        return _result("missing", "artifact")
    if ref.get("revisionDigest") != artifact["revisionDigest"]:
        return _result("stale", "revision-digest")
    if kind == "diagram_element":
        eid = payload.get("elementId")
        if not isinstance(eid, str):
            return _result("unsupported", "element-id")
        if eid not in artifact.get("elements", ()):
            return _result("missing", "element")
        return _result("resolved", elementId=eid)
    signal = payload.get("signal")
    if not isinstance(signal, str) or not signal:
        return _result("unsupported", "signal-name")
    ids = artifact.get("signals", {}).get(signal)
    if not ids:
        return _result("missing", "signal")
    if len(ids) > 1:
        return _result("ambiguous", "signal", candidates=list(ids))
    domain = payload.get("domain")
    if domain is not None and artifact.get("domains", {}).get(signal) != domain:
        return _result("rejected", "domain-mismatch")
    if payload.get("unit") != artifact.get("timeUnit"):
        return _result("rejected", "time-unit-mismatch")
    if kind == "signal_slice":
        return _result("resolved", signalId=ids[0])
    start, end = payload.get("start"), payload.get("end")
    if type(start) is not int or type(end) is not int or not 0 <= start <= end:
        return _result("unsupported", "range")
    return _result("resolved", signalId=ids[0], start=start, end=end)
