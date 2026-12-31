"""Candidate data types for failure analysis (docs/62 §9.1). Not part of schema v1."""

CLASSIFICATIONS = ("RTL", "検証環境", "仕様曖昧", "構成", "infra", "未確定", "unknown")
VALUE_STATES = ("known", "unavailable")

FAILURE_EVENT = dict(required=("runId", "checkpointRef", "instanceRef", "expected", "actual",
                               "logAnchorRefs", "waveRefs", "classification"),
                     optional=("eventTime", "samplePhase", "transactionId", "comparisonMask", "timebaseId", "timeUnit", "clockDomain"),
                     lists=("logAnchorRefs", "waveRefs"))
CAUSAL_CANDIDATE = dict(required=("failureRef", "upstreamRefs", "dependencyPaths", "observedMismatchRefs",
                                  "hypothesis", "counterEvidenceRefs", "missingEvidenceRefs", "reviewState"),
                        optional=(),
                        lists=("upstreamRefs", "dependencyPaths", "observedMismatchRefs",
                               "counterEvidenceRefs", "missingEvidenceRefs"))
DEBUG_SESSION = dict(required=("id", "snapshotId", "profileId", "runId", "selectedFailureRef",
                               "investigationHistory"),
                     optional=(), lists=("investigationHistory",))


def _shape(obj, spec, errors):
    if not isinstance(obj, dict):
        errors.append("not an object")
        return False
    for key in spec["required"]:
        if key not in obj:
            errors.append(f"missing {key}")
    for key in obj:
        if key not in spec["required"] and key not in spec["optional"]:
            errors.append(f"unknown field {key}")
    for key in spec["lists"]:
        if key in obj and not (isinstance(obj[key], list) and all(isinstance(x, str) and x for x in obj[key])):
            errors.append(f"{key} must be a list of non-empty strings")
    return True


def _text(obj, key, errors):
    if key in obj and not (isinstance(obj[key], str) and obj[key]):
        errors.append(f"{key} must be a non-empty string")


def _value(obj, key, errors):
    item = obj.get(key)
    if key not in obj:
        return
    if not isinstance(item, dict) or item.get("state") not in VALUE_STATES:
        errors.append(f"{key}.state must be one of {VALUE_STATES}")
    elif item["state"] == "known" and item.get("value") is None:
        errors.append(f"{key} is known but has no value")
    elif item["state"] == "unavailable" and "value" in item:
        errors.append(f"{key} is unavailable but has a value")


def check_failure_event(event):
    errors = []
    if not _shape(event, FAILURE_EVENT, errors):
        return errors
    for key in ("runId", "checkpointRef", "instanceRef"):
        _text(event, key, errors)
    _value(event, "expected", errors)
    _value(event, "actual", errors)
    for key in ("samplePhase", "transactionId", "timebaseId", "timeUnit", "clockDomain"):
        _text(event, key, errors)
    if "comparisonMask" in event and not (isinstance(event["comparisonMask"], str)
            and event["comparisonMask"] and all(c in "01" for c in event["comparisonMask"])):
        errors.append("comparisonMask must be a binary string")
    if "eventTime" in event and (isinstance(event["eventTime"], bool) or not isinstance(event["eventTime"], int)
                                 or event["eventTime"] < 0):
        errors.append("eventTime must be a non-negative integer when present")
    if "classification" in event and event["classification"] not in CLASSIFICATIONS:
        errors.append("classification is not a documented category")
    return errors


def check_causal_candidate_shape(candidate):
    errors = []
    if not _shape(candidate, CAUSAL_CANDIDATE, errors):
        return errors
    for key in ("failureRef", "hypothesis", "reviewState"):
        _text(candidate, key, errors)
    return errors


def check_causal_candidate(candidate):
    errors = check_causal_candidate_shape(candidate)
    if errors or not isinstance(candidate, dict):
        return errors
    if candidate.get("reviewState") == "approved":
        if candidate.get("missingEvidenceRefs"):
            errors.append("approved candidate still has missingEvidenceRefs")
        if not candidate.get("observedMismatchRefs"):
            errors.append("approved candidate has no observedMismatchRefs")
    return errors


def check_debug_session(session):
    errors = []
    if not _shape(session, DEBUG_SESSION, errors):
        return errors
    for key in ("id", "snapshotId", "profileId", "runId", "selectedFailureRef"):
        _text(session, key, errors)
    return errors


def candidate_display_state(candidate):
    """Only an approved candidate with no missing evidence is shown as confirmed."""
    if check_causal_candidate(candidate):
        return "invalid"
    if candidate["reviewState"] == "approved":
        return "confirmed"
    return "unconfirmed"


def event_time_state(event):
    return "unknown" if event.get("eventTime") is None else "known"


def check_session_consistency(session, events, candidates=()):
    """Cross-record checks: run and failure references must belong together."""
    errors = check_debug_session(session)
    if errors:
        return errors
    by_ref = {e["id"]: e for e in events if isinstance(e, dict) and "id" in e}
    selected = by_ref.get(session["selectedFailureRef"])
    if selected is None:
        errors.append("selectedFailureRef not found")
    else:
        if selected.get("runId") != session["runId"]:
            errors.append("selectedFailureRef belongs to a different run")
        _check_version(selected, session, "selectedFailureRef", errors)
    for cand in candidates:
        ref = by_ref.get(cand.get("failureRef"))
        if ref is None:
            errors.append(f"candidate failureRef {cand.get('failureRef')} not found")
        elif ref.get("runId") != session["runId"]:
            errors.append("candidate belongs to a different run")
        _check_version(cand, session, "candidate", errors)
        if ref is not None:
            _check_version(ref, session, "candidate failure event", errors)
    return errors


def _check_version(record, session, label, errors):
    # snapshotId/profileId are not spec fields of these types; compared only when a record carries them.
    for key in ("snapshotId", "profileId"):
        if key in record and record[key] != session[key]:
            errors.append(f"{label} {key} differs from session")
