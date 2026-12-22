"""Read-only display model for FAIL analysis (docs/62 9.3). Manual records only; nothing is inferred."""

REQUIRED_FAILURE = ("runId", "checkpointRef", "expected", "actual")


def _failure_row(event):
    return dict(runId=event["runId"], checkpointRef=event["checkpointRef"], instanceRef=event.get("instanceRef"),
                eventTime=event.get("eventTime"), expected=event["expected"], actual=event["actual"],
                logAnchorRefs=list(event.get("logAnchorRefs", [])), waveRefs=list(event.get("waveRefs", [])),
                classification=event.get("classification") or "unknown")


def candidate_state(candidate):
    """'confirmed' needs human approval, an observed mismatch and no missing evidence."""
    if candidate.get("reviewState") != "approved":
        return "unreviewed"
    if not candidate.get("observedMismatchRefs") or candidate.get("missingEvidenceRefs"):
        return "insufficient_evidence"
    return "confirmed"


def wave_range(event, margin):
    time = event.get("eventTime")
    if not isinstance(time, int) or isinstance(time, bool) or not isinstance(margin, int) or margin < 0:
        return None
    return dict(start=max(0, time - margin), end=time + margin, runId=event["runId"])


def build_view(session, failures, mismatches, candidates, margin=10):
    """Three separate columns plus excluded records. Other-run/snapshot/profile data is excluded, never merged."""
    run = session["runId"]
    for event in failures:
        missing = [k for k in REQUIRED_FAILURE if event.get(k) in (None, "")]
        if missing:
            raise ValueError("FailureEvent missing " + ",".join(missing))

    def in_scope(r):
        return (r.get("snapshotId", session["snapshotId"]) == session["snapshotId"]
                and r.get("profileId", session["profileId"]) == session["profileId"])

    excluded = [e for e in failures if not in_scope(e)]
    usable = [e for e in failures if in_scope(e)]
    reported = sorted((e for e in usable if e["runId"] == run),
                      key=lambda e: (e.get("eventTime") is None, e.get("eventTime") or 0))
    history = [_failure_row(e) for e in usable if e["runId"] != run]
    same = [m for m in mismatches if m.get("runId") == run and in_scope(m)]
    excluded += [m for m in mismatches if m not in same]
    timed = [m for m in same if isinstance(m.get("eventTime"), int)]
    if not same:
        first = dict(state="unknown", reason="no observed mismatch registered")
    elif len(timed) != len(same):
        first = dict(state="unknown", reason="mismatch without time; order undetermined",
                     mismatchRefs=[m["id"] for m in same])
    else:
        top = min(m["eventTime"] for m in timed)
        first = dict(state="observed", eventTime=top,
                     mismatchRefs=sorted(m["id"] for m in timed if m["eventTime"] == top))
    cands = []
    for c in candidates:
        if not in_scope(c):
            excluded.append(c)
            continue
        state = candidate_state(c)
        cands.append(dict(c, displayState=state, displayLabel="確定(承認済)" if state == "confirmed" else "仮説"))
    return dict(sessionId=session["id"], snapshotId=session["snapshotId"], profileId=session["profileId"],
                runId=run, firstObservedMismatch=first,
                reportedFailures=[_failure_row(e) for e in reported], priorRunFailures=history,
                causalCandidates=cands,
                waveRanges=[r for r in (wave_range(e, margin) for e in reported) if r],
                excluded=excluded)
