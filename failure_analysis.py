"""FAIL analysis procedure (docs/62 9.2). Pure functions over plain dicts; no execution, no AI.
Causality is never confirmed here: candidates stay reviewState "candidate" until a human classifies."""
from collections import deque

CLASSES = ("rtl", "verification_env", "spec_ambiguity", "config", "infra", "undetermined")
UNKNOWN = "unknown"


def check_freshness(session, run):
    """Step 1: manifest/freshness. Returns (ok, reasons); anything but current/same snapshot+profile is blocked."""
    reasons = []
    if not run:
        return False, ["run_missing"]
    if run.get("freshness") != "current":
        reasons.append("run_" + str(run.get("freshness") or UNKNOWN))
    if run.get("provenance") == "synthetic":
        reasons.append("synthetic_run")
    if run.get("snapshotId") != session.get("snapshotId"):
        reasons.append("snapshot_mismatch")
    if run.get("profileId") != session.get("profileId"):
        reasons.append("profile_mismatch")
    if run.get("runId") != session.get("runId"):
        reasons.append("run_mismatch")
    return not reasons, reasons


def restore_failure(row, run_id):
    """Step 2: FailureEvent from a checkpoint result. Absent values are unknown, never zero/empty-as-fact."""
    if row.get("status") != "fail":
        raise ValueError("Checkpoint result is not a FAIL")
    return dict(runId=run_id, checkpointRef=row.get("checkpointRef"), instanceRef=row.get("instanceRef", UNKNOWN),
                eventTime=row.get("eventTime"), expected=row.get("expected", UNKNOWN), actual=row.get("actual", UNKNOWN),
                logAnchorRefs=list(row.get("logAnchorRefs") or ()), waveRefs=list(row.get("waveRefs") or ()),
                classification=UNKNOWN)


def prior_mismatches(failure, events):
    """Step 3: mismatches of the same run, with time relation. Other runs are excluded (DBG-D04)."""
    out = []
    for event in events:
        if event.get("runId") != failure["runId"] or event.get("checkpointRef") == failure["checkpointRef"]:
            continue
        t, f = event.get("eventTime"), failure["eventTime"]
        relation = UNKNOWN if t is None or f is None else "before" if t < f else "same_time" if t == f else "after"
        out.append(dict(event, relation=relation))
    out.sort(key=lambda e: (e["relation"] != "before", e.get("eventTime") is None, e.get("eventTime") or 0, str(e.get("checkpointRef"))))
    return out


def upstream_paths(graph, start, limit=100):
    """Step 4: BFS over structural dependencies (node -> upstream nodes), cycle-safe. Returns {node: path}."""
    paths, queue = {}, deque([(start, (start,))])
    seen = {start}
    while queue and len(paths) < limit:
        node, path = queue.popleft()
        for up in graph.get(node, ()):
            if up not in seen:
                seen.add(up)
                paths[up] = list(path + (up,))
                queue.append((up, path + (up,)))
    return paths


def verify_values(failure, wave, log):
    """Step 5: compare reported actual with waveform/log at the event time. Missing data -> missingEvidence."""
    missing, checks = [], []
    for kind, source in (("wave", wave), ("log", log)):
        refs = failure["waveRefs"] if kind == "wave" else failure["logAnchorRefs"]
        if not source or not refs:
            missing.append(kind)
            continue
        for ref in refs:
            if ref not in source:
                missing.append(f"{kind}:{ref}")
            elif failure["eventTime"] is None or failure["actual"] == UNKNOWN:
                checks.append(dict(ref=ref, result=UNKNOWN))
            else:
                value = source[ref].get(failure["eventTime"], None)
                checks.append(dict(ref=ref, observed=value, result=UNKNOWN if value is None else
                                   "match" if value == failure["actual"] else "differs"))
    for c in checks:
        if c["result"] == UNKNOWN and c["ref"] not in missing:
            missing.append(c["ref"])
    return dict(checks=checks, missingEvidence=missing)


def build_candidates(failure, mismatches, paths, verification):
    """Step 6: candidates with counter-evidence. Never confirmed; temporal precedence alone is not causal."""
    out = []
    contradicted = any(c["result"] == "differs" for c in verification["checks"])
    for m in mismatches:
        ref = m.get("instanceRef")
        path = paths.get(ref)
        if path is None:
            continue
        counter = []
        if m["relation"] != "before":
            counter.append(f"mismatch_not_earlier:{m['relation']}")
        if contradicted:
            counter.append("wave_or_log_differs_from_reported_actual")
        out.append(dict(failureRef=failure["checkpointRef"], upstreamRefs=[ref], dependencyPaths=[path],
                        observedMismatchRefs=[m["checkpointRef"]], hypothesis="upstream_mismatch",
                        counterEvidenceRefs=counter, missingEvidenceRefs=list(verification["missingEvidence"]),
                        reviewState="candidate"))
    out.append(dict(failureRef=failure["checkpointRef"], upstreamRefs=[], dependencyPaths=[], observedMismatchRefs=[],
                    hypothesis="checker_error", counterEvidenceRefs=[],
                    missingEvidenceRefs=list(verification["missingEvidence"]), reviewState="candidate"))
    return out


def classify(record, category, reviewer):
    """Step 7: human classification only. Returns a new record; original FAIL is kept."""
    if category not in CLASSES:
        raise ValueError("Unknown classification")
    if not reviewer:
        raise ValueError("Reviewer required")
    return dict(record, classification=category, reviewedBy=reviewer,
                reviewState="undetermined" if category == "undetermined" else "human_classified")


def analyze(session, run, row, events, graph, wave=None, log=None):
    ok, reasons = check_freshness(session, run)
    if not ok:
        return dict(state="blocked", reasons=reasons, candidates=[])
    failure = restore_failure(row, run["runId"])
    mismatches = prior_mismatches(failure, events)
    paths = upstream_paths(graph, failure["instanceRef"])
    verification = verify_values(failure, wave, log)
    return dict(state="analyzed", failure=failure, mismatches=mismatches, verification=verification,
                candidates=build_candidates(failure, mismatches, paths, verification),
                reproduction="requires_explicit_63_operation")
