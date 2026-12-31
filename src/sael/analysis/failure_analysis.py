"""FAIL analysis procedure (docs/62 9.2). Pure functions over plain dicts; no execution, no AI.
Causality is never confirmed here: candidates stay reviewState "candidate" until a human classifies."""
from collections import deque
import hashlib
import json
from pathlib import Path
import re

from sael.analysis import failure_analysis_model as fm
from sael.analysis import signal_dataflow as sdf

CLASSES = ("rtl", "verification_env", "spec_ambiguity", "config", "infra", "undetermined")
CLASS_LABELS = dict(rtl="RTL", verification_env="検証環境", spec_ambiguity="仕様曖昧", config="構成",
                    infra="infra", undetermined="未確定")
UNKNOWN = "unknown"
ENVELOPE_KEYS = ("id", "snapshotId", "profileId", "provenance")


def _time(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _known(value):
    return value["value"] if isinstance(value, dict) and value.get("state") == "known" else None


def _typed(value):
    if isinstance(value, dict) and value.get("state") in fm.VALUE_STATES:
        if value.get("state") == "known" and value.get("value") is None:
            return {"state": "unavailable"}
        return value
    if value is None:
        return {"state": "unavailable"}
    return {"state": "known", "value": value}


def _scoped(record, session):
    return (all(k in record and record[k] == session.get(k) for k in ("snapshotId", "profileId"))
            and str(record.get("provenance") or "").lower() not in ("demo", "synthetic"))


def _in_run(record, session):
    return (all(k in record and record[k] == session.get(k) for k in ("runId", "snapshotId", "profileId"))
            and str(record.get("provenance") or "").lower() not in ("demo", "synthetic"))


def _evidence_values(source, session, tick=None, phase=None, transaction=None):
    """Unwrap scoped adapter evidence; reject foreign runs before comparing values."""
    if not isinstance(source, dict):
        return None
    if phase is not None and source.get("samplePhase") != phase:
        return None
    if transaction is not None and source.get("transactionId") != transaction:
        return None
    if "values" in source and isinstance(source["values"], dict):
        if not all(source.get(k) == session.get(k) for k in ("runId", "snapshotId", "profileId")):
            return None
        if not _in_run(source, session):
            return None
        values = source["values"]
        if "coveredRanges" in source:
            # A held value cannot cross a dump gap or an unverified range boundary.
            ranges = source["coveredRanges"]
            if _time(tick) is None or not isinstance(ranges, list):
                return None
            previous, start = 0, None
            for pair in ranges:
                if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                        or any(_time(t) is None for t in pair) or pair[0] < previous or pair[0] >= pair[1]):
                    return None
                previous = pair[1]
                if pair[0] <= tick < pair[1]:
                    start = pair[0]
            if start is None:
                return None
            def normalized(changes):
                result = {}
                for t, value in changes.items():
                    if isinstance(t, str) and re.fullmatch(r"(?:0|[1-9][0-9]{0,127})", t):
                        t = int(t)
                    if _time(t) is not None and start <= t <= tick:
                        if t in result:
                            return {}  # Ambiguous duplicate time.
                        result[t] = value
                return result
            return {ref: normalized(changes) for ref, changes in values.items() if isinstance(changes, dict)}
        return values
    # Legacy in-process maps have no phase or transaction provenance.
    return None if phase is not None or transaction is not None else source


def check_freshness(session, run):
    """Step 1: manifest/freshness. Returns (ok, reasons); anything but current/same snapshot+profile is blocked."""
    reasons = []
    if not run:
        return False, ["run_missing"]
    reasons += ["manifest_missing_" + k for k in ("runId", "snapshotId", "profileId")
                if not isinstance(run.get(k), str) or not run.get(k)]
    if run.get("freshness") != "current":
        reasons.append("run_" + str(run.get("freshness") or UNKNOWN))
    if str(run.get("provenance") or "").lower() == "synthetic":
        reasons.append("synthetic_run")
    if str(run.get("provenance") or "").lower() == "demo":
        reasons.append("demo_run")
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
    event = dict(runId=run_id, checkpointRef=row.get("checkpointRef"), instanceRef=row.get("instanceRef") or UNKNOWN,
                 expected=_typed(row.get("expected")), actual=_typed(row.get("actual")),
                 logAnchorRefs=list(row.get("logAnchorRefs") or ()), waveRefs=list(row.get("waveRefs") or ()),
                 classification=UNKNOWN)
    if row.get("eventTime") is not None:
        event["eventTime"] = row["eventTime"]
    for key in ("samplePhase", "transactionId", "comparisonMask", "timebaseId", "timeUnit", "clockDomain"):
        if row.get(key) is not None:
            event[key] = row[key]
    return event


def restore_from_evidence(item, checkpoint_id, expected=None):
    """Step 2 from a CheckpointEvidence row. The row carries no expected/actual/time, so those stay unknown
    unless the row records them; expected comes from the checkpoint definition supplied by the caller."""
    row = dict(status=item.get("status"), checkpointRef=checkpoint_id, instanceRef=item.get("instanceRef"),
               expected=expected, actual=item.get("actual"), eventTime=item.get("eventTime"))
    row.update({key: item[key] for key in ("samplePhase", "transactionId", "comparisonMask", "timebaseId",
                                          "timeUnit", "clockDomain") if key in item})
    return restore_failure(row, item["runId"])


def prior_mismatches(failure, events):
    """Step 3: mismatches of the same run, with time relation. Other runs are excluded (DBG-D04).
    Only the failure's own event is dropped; the same checkpoint on another instance or time is kept."""
    out = []
    for event in events:
        same_observation = (event.get("checkpointRef") == failure["checkpointRef"]
                            and event.get("instanceRef") == failure.get("instanceRef")
                            and event.get("eventTime") == failure.get("eventTime")
                            and all(event.get(k) == failure.get(k) for k in
                                    ("samplePhase", "transactionId", "checkerId", "comparisonMask",
                                     "timebaseId", "timeUnit", "clockDomain")))
        if event.get("runId") != failure["runId"] or same_observation:
            continue
        t, f = _time(event.get("eventTime")), _time(failure.get("eventTime"))
        event_basis, failure_basis = mismatch_time_basis(event), mismatch_time_basis(failure)
        # Equal ticks can be reported as simultaneous at the time-axis level;
        # phase ordering remains unknown and is never used to infer causality.
        relation = (UNKNOWN if t is None or f is None or event_basis[:3] != failure_basis[:3]
                    else "same_time" if t == f else UNKNOWN if event_basis[3] != failure_basis[3]
                    else "before" if t < f else "after")
        out.append(dict(event, relation=relation))
    out.sort(key=lambda e: (e["relation"] != "before", _time(e.get("eventTime")) is None,
                            _time(e.get("eventTime")) or 0, str(e.get("checkpointRef"))))
    return out


def build_dependency_graph(edges):
    """docs/75 6.1 PathEdge objects -> {consumer instanceRef: [producer instanceRef]}. Each edge is validated
    by signal_dataflow.parse_edge; certainty and guardRefs are not interpreted here."""
    graph, seen = {}, set()
    for edge in edges:
        parsed = sdf.parse_edge(edge)
        consumer, producer = parsed.toEndpoint.instanceRef, parsed.fromEndpoint.instanceRef
        if (consumer, producer) not in seen:
            seen.add((consumer, producer))
            graph.setdefault(consumer, []).append(producer)
    return graph


def dependency_notes(edges):
    """{(consumer, producer): [(certainty, guardRefs)]} from the same PathEdge objects."""
    notes = {}
    for edge in edges:
        parsed = sdf.parse_edge(edge)
        key = parsed.toEndpoint.instanceRef, parsed.fromEndpoint.instanceRef
        notes.setdefault(key, []).append((parsed.certainty, list(parsed.guardRefs)))
    return notes


def upstream_slice(graph, start, limit=100, max_depth=16, edge_budget=4096, checkpoint=None):
    """Bounded structural BFS. Preserve the next edge when a node has many drivers.

    Resume only against the same immutable graph and start. Callers must bind the
    checkpoint to their graph revision before persisting or accepting it.
    """
    if (type(limit) is not int or not 1 <= limit <= 10000 or type(max_depth) is not int
            or not 1 <= max_depth <= 64 or type(edge_budget) is not int or not 1 <= edge_budget <= 100000):
        raise ValueError("Invalid dependency exploration bound")
    if not isinstance(graph, dict):
        graph = build_dependency_graph(graph)
    if checkpoint is None:
        parents, depths, queue, deferred = {start: None}, {start: 0}, deque([(start, 0)]), []
    else:
        if checkpoint.get("start") != start:
            raise ValueError("Dependency checkpoint start mismatch")
        parents = dict(checkpoint["parents"])
        depths = dict(checkpoint["depths"])
        queue = deque((node, index) for node, index in checkpoint["queue"])
        deferred = list(checkpoint["depthDeferred"])
        if len(parents) > limit + 1:
            raise ValueError("Dependency bound smaller than checkpoint")
        pending = []
        for node in deferred:
            if depths[node] < max_depth:
                queue.append((node, 0))
            else:
                pending.append(node)
        deferred = pending
    inspected = 0
    while queue and inspected < edge_budget:
        node, index = queue[0]
        neighbors = graph.get(node, ())
        if index >= len(neighbors):
            queue.popleft()
            continue
        if depths[node] >= max_depth:
            deferred.append(node)
            queue.popleft()
            continue
        upstream = neighbors[index]
        if upstream not in parents and len(parents) - 1 >= limit:
            break
        queue[0] = (node, index + 1)
        inspected += 1
        if upstream not in parents:
            parents[upstream] = node
            depths[upstream] = depths[node] + 1
            queue.append((upstream, 0))
    paths = {}
    for node in parents:
        if node == start:
            continue
        path, cursor = [], node
        while cursor is not None:
            path.append(cursor)
            cursor = parents[cursor]
        paths[node] = path[::-1]
    state = dict(start=start, parents=parents, depths=depths, queue=list(queue), depthDeferred=deferred)
    return dict(paths=paths, checkpoint=state, inspectedEdges=inspected,
                complete=not queue and not deferred,
                frontierCount=len(queue) + len(deferred),
                bounds=dict(nodes=limit, depth=max_depth, edgesPerSlice=edge_budget))


def upstream_paths(graph, start, limit=100):
    """Compatibility view of the first bounded dependency exploration."""
    return upstream_slice(graph, start, limit=limit)["paths"]


def _held_value(changes, time):
    """Value held at time in a change-point map {time: value}: the latest change at or before time."""
    held = [t for t in changes if isinstance(t, int) and t <= time]
    return changes[max(held)] if held else None


def compare_observed(actual, observed, mask=None):
    """Compare recorded bits conservatively. Unknown bits never establish a match."""
    if actual is None or observed is None:
        return UNKNOWN
    if mask is None:
        def bit_string(value):
            return isinstance(value, str) and bool(value) and all(c in "01xXzZ" for c in value)
        if bit_string(actual) and bit_string(observed) and len(actual) != len(observed):
            return UNKNOWN
        if (isinstance(actual, str) and isinstance(observed, str) and len(actual) == len(observed)
                and actual and all(c in "01xXzZ" for c in actual + observed)):
            return compare_observed(actual, observed, "1" * len(actual))
        if type(actual) is not type(observed):
            return UNKNOWN
        return "match" if actual == observed else "differs"
    if not isinstance(mask, str) or not mask or any(c not in "01" for c in mask) or "1" not in mask:
        return UNKNOWN
    def bits(value):
        if type(value) is int and value >= 0 and value.bit_length() <= len(mask):
            return format(value, "0%db" % len(mask))
        if isinstance(value, str) and len(value) == len(mask) and all(c in "01xXzZ" for c in value):
            return value.lower()
        return None
    left, right = bits(actual), bits(observed)
    if left is None or right is None:
        return UNKNOWN
    pairs = [(a, b) for a, b, selected in zip(left, right, mask) if selected == "1"]
    if any(a in "01" and b in "01" and a != b for a, b in pairs):
        return "differs"
    return UNKNOWN if any(a not in "01" or b not in "01" for a, b in pairs) else "match"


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
            elif _time(failure.get("eventTime")) is None or _known(failure["actual"]) is None:
                checks.append(dict(ref=ref, result=UNKNOWN))
            else:
                value = _held_value(source[ref], failure["eventTime"])
                checks.append(dict(ref=ref, observed=value, result=UNKNOWN if value is None else
                                   compare_observed(_known(failure["actual"]), value, failure.get("comparisonMask"))))
    for c in checks:
        if c["result"] == UNKNOWN and c["ref"] not in missing:
            missing.append(c["ref"])
    return dict(checks=checks, missingEvidence=missing)


def _path_gaps(path, notes):
    """Non-exact certainty and unresolved guards along a path are undetermined, not confirmed."""
    gaps = []
    for consumer, producer in zip(path, path[1:]):
        for certainty, guards in notes.get((consumer, producer), ()):
            if certainty != "exact":
                gaps.append(f"dependency_certainty:{certainty}:{producer}->{consumer}")
            gaps += [f"guard:{g}:{producer}->{consumer}" for g in guards]
    return gaps


def build_candidates(failure, mismatches, paths, verification, notes):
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
        missing = list(verification["missingEvidence"]) + _path_gaps(path, notes)
        out.append(dict(failureRef=failure["checkpointRef"], upstreamRefs=[ref], dependencyPaths=[" -> ".join(path)],
                        observedMismatchRefs=[m["checkpointRef"]], hypothesis="upstream_mismatch",
                        counterEvidenceRefs=counter, missingEvidenceRefs=missing,
                        reviewState="candidate"))
    out.append(dict(failureRef=failure["checkpointRef"], upstreamRefs=[], dependencyPaths=[], observedMismatchRefs=[],
                    hypothesis="checker_error", counterEvidenceRefs=[],
                    missingEvidenceRefs=list(verification["missingEvidence"]), reviewState="candidate"))
    return out


def reproduction_request(failure):
    """A request for the explicit docs/63 rerun operation. Nothing is executed or approved here."""
    return dict(operation="63_explicit_rerun", state="not_executed", approval="required",
                runId=failure["runId"], checkpointRef=failure["checkpointRef"],
                instanceRef=failure.get("instanceRef"), eventTime=failure.get("eventTime"),
                samplePhase=failure.get("samplePhase"), transactionId=failure.get("transactionId"),
                comparisonMask=failure.get("comparisonMask"))


def record_rerun(history, rerun):
    """Append a rerun result (made by the 63 operation) to the history. Earlier entries, including the
    original FAIL, are kept; a runId is never reused (docs/63 9.1)."""
    for key in ("runId", "status"):
        if not isinstance(rerun.get(key), str) or not rerun[key]:
            raise ValueError("rerun needs " + key)
    if any(h.get("runId") == rerun["runId"] for h in history):
        raise ValueError("runId already in history")
    return [dict(h) for h in history] + [dict(rerun, origin="63_explicit_rerun")]


def navigation_links(failure):
    """Both directions between the FAIL and its evidence refs. Only refs the failure already carries."""
    targets = ([("checkpoint", failure["checkpointRef"]), ("instance", failure.get("instanceRef"))]
               + [("log", r) for r in failure.get("logAnchorRefs", ())]
               + [("wave", r) for r in failure.get("waveRefs", ())])
    targets = [(k, r) for k, r in targets if r and r != UNKNOWN]
    key = dict(runId=failure["runId"], checkpointRef=failure["checkpointRef"])
    return dict(forward=[dict(kind=k, ref=r) for k, r in targets],
                backward=[dict(kind=k, ref=r, failure=key) for k, r in targets])


def classify(record, category, reviewer):
    """Step 7: human classification only; returns a new record. Reviewer is required but not stored (no 9.1 field)."""
    if category not in CLASSES:
        raise ValueError("Unknown classification")
    if not reviewer:
        raise ValueError("Reviewer required")
    if "checkpointRef" in record:
        return dict(record, classification=CLASS_LABELS[category])
    return dict(record, reviewState="undetermined" if category == "undetermined" else "human_classified")


def analyze(session, run, row, events, graph, wave=None, log=None):
    ok, reasons = check_freshness(session, run)
    if not ok:
        return dict(state="blocked", reasons=reasons, candidates=[])
    if any(k in row and row[k] != session.get(k) for k in ("runId", "snapshotId", "profileId")):
        return dict(state="blocked", reasons=["checkpoint_scope_mismatch"], candidates=[])
    failure = restore_failure(row, run["runId"])
    mismatches = prior_mismatches(failure, [e for e in events if _in_run(e, session)])
    exploration = upstream_slice(graph, failure["instanceRef"])
    paths = exploration["paths"]
    notes = {} if isinstance(graph, dict) else dependency_notes(graph)
    verification = verify_values(failure, _evidence_values(wave, session, failure.get("eventTime"), failure.get("samplePhase"), failure.get("transactionId")),
                                 _evidence_values(log, session, failure.get("eventTime"), failure.get("samplePhase"), failure.get("transactionId")))
    return dict(state="analyzed", failure=failure, mismatches=mismatches, verification=verification,
                dependencyExploration={k: v for k, v in exploration.items() if k != "paths"},
                candidates=build_candidates(failure, mismatches, paths, verification, notes),
                reproduction="requires_explicit_63_operation", reproductionRequest=reproduction_request(failure))


# Read-only display model for FAIL analysis (docs/62 9.3). Manual records only; nothing is inferred.
REQUIRED_FAILURE = ("runId", "checkpointRef", "expected", "actual")


def _failure_row(event):
    return dict(eventId=event.get("id"), runId=event["runId"], checkpointRef=event["checkpointRef"], instanceRef=event.get("instanceRef"),
                checkerId=event.get("checkerId"), condition=event.get("condition"),
                dependencyCandidates=event.get("dependencyCandidates"),
                eventTime=event.get("eventTime"), samplePhase=event.get("samplePhase"),
                timebaseId=event.get("timebaseId"), timeUnit=event.get("timeUnit"), clockDomain=event.get("clockDomain"),
                transactionId=event.get("transactionId"), comparisonMask=event.get("comparisonMask"),
                expected=event["expected"], actual=event["actual"],
                logAnchorRefs=list(event.get("logAnchorRefs", [])), waveRefs=list(event.get("waveRefs", [])),
                classification=event.get("classification") or "unknown")


def failure_clusters(rows):
    """Group repeated observed signatures within a run as hypotheses, retaining every row."""
    groups = {}
    for index, row in enumerate(rows):
        fields = [row.get(k) for k in ("runId", "checkpointRef", "instanceRef", "expected", "actual", "classification",
                                      "checkerId", "condition", "samplePhase", "transactionId", "comparisonMask",
                                      "dependencyCandidates")]
        # Typed unavailable values cannot establish a repeated observation.
        def missing(value):
            return (value is None or value == "" or value == "unknown" or
                    isinstance(value, dict) and "state" in value and
                    (value["state"] != "known" or value.get("value") is None))
        if any(missing(v) for v in fields[:5]):
            continue
        signature = hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True,
                                               separators=(",", ":")).encode("utf-8")).hexdigest()
        group = groups.setdefault(signature, dict(signature=signature, runId=fields[0], checkpointRef=fields[1],
                                                  instanceRef=fields[2], indices=[]))
        group["indices"].append(index)
    return [g for g in groups.values() if len(g["indices"]) > 1]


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
    return dict(start=max(0, time - margin), end=time + margin, runId=event["runId"], margin=margin)


def mismatch_time_basis(event):
    """Only an explicit shared timebase permits cross-domain ordering."""
    def label(key):
        value = event.get(key)
        return value if isinstance(value, str) and value else None
    timebase = label("timebaseId")
    return timebase, label("timeUnit"), None if timebase else label("clockDomain"), label("samplePhase")


def build_view(session, failures, mismatches, candidates, margin=10):
    """Three separate columns plus excluded records. Other-run/snapshot/profile data is excluded, never merged."""
    run = session["runId"]
    for event in failures:
        missing = [k for k in REQUIRED_FAILURE if event.get(k) in (None, "")]
        if missing:
            raise ValueError("FailureEvent missing " + ",".join(missing))

    def in_scope(r):
        return _scoped(r, session)

    excluded = [e for e in failures if not in_scope(e)]
    usable = [e for e in failures if in_scope(e)]
    reported = sorted((e for e in usable if e["runId"] == run),
                      key=lambda e: (_time(e.get("eventTime")) is None, _time(e.get("eventTime")) or 0))
    history = [_failure_row(e) for e in usable if e["runId"] != run]
    same = [m for m in mismatches if m.get("runId") == run and in_scope(m)]
    excluded += [m for m in mismatches if m not in same]
    timed = [m for m in same if _time(m.get("eventTime")) is not None]
    if not same:
        first = dict(state="unknown", reason="no observed mismatch registered")
    elif len(timed) != len(same):
        first = dict(state="unknown", reason="mismatch without time; order undetermined",
                     mismatchRefs=[m["id"] for m in same])
    elif len({mismatch_time_basis(m) for m in timed}) > 1:
        # Cycle numbers in different domains are not a shared time axis.
        # Preserve each group's first observation without claiming a global first.
        groups = {}
        for m in timed:
            groups.setdefault(mismatch_time_basis(m), []).append(m)
        first = dict(state="unknown", reason="incompatible time bases or sampling phases; order undetermined",
                     mismatchRefs=sorted(m["id"] for m in same), timeGroups=[])
        for basis, group in sorted(groups.items(), key=lambda pair: repr(pair[0])):
            tick = min(m["eventTime"] for m in group)
            first["timeGroups"].append(dict(timebase=basis[0], unit=basis[1], domain=basis[2], phase=basis[3],
                eventTime=tick, mismatchRefs=sorted(m["id"] for m in group if m["eventTime"] == tick)))
    else:
        top = min(m["eventTime"] for m in timed)
        first = dict(state="observed", eventTime=top,
                     mismatchRefs=sorted(m["id"] for m in timed if m["eventTime"] == top))
        first["observations"] = [dict(id=m["id"], runId=run, time=m["eventTime"],
            checkpoint=m.get("checkpointRef"), instance=m.get("instanceRef"),
            expected=_typed(m.get("expected")), actual=_typed(m.get("actual")),
            samplePhase=m.get("samplePhase"), transactionId=m.get("transactionId"),
            logs=list(m.get("logAnchorRefs") or ()), waves=list(m.get("waveRefs") or ()),
            suggestedWindows=[wave_range(m, margin)] if wave_range(m, margin) else [])
            for m in sorted(timed, key=lambda m: m["id"]) if m["eventTime"] == top]
    same_ids = {m.get("id") for m in same}
    reported_refs = {ref for e in reported for ref in (e.get("id"), e["checkpointRef"]) if ref}
    cands = []
    for c in candidates:
        if not in_scope(c) or c.get("runId", run) != run or str(c.get("provenance") or "").lower() in ("demo", "synthetic"):
            excluded.append(c)
            continue
        state = candidate_state(c)
        resolved = c.get("failureRef") in reported_refs and set(c.get("observedMismatchRefs") or ()) <= same_ids
        if state == "confirmed" and not resolved:
            state = "unresolved"
        cands.append(dict(c, displayState=state, displayLabel="確定(承認済)" if state == "confirmed" else "仮説"))
    reported_rows = [dict(_failure_row(e), navigation=navigation_links(e), suggestedWindow=wave_range(e, margin))
                     for e in reported]
    return dict(sessionId=session["id"], snapshotId=session["snapshotId"], profileId=session["profileId"],
                runId=run, firstObservedMismatch=first,
                reportedFailures=reported_rows, failureClusters=failure_clusters(reported_rows), priorRunFailures=history,
                causalCandidates=cands,
                waveRanges=[r for r in (wave_range(e, margin) for e in reported) if r],
                excluded=excluded)


def _check_records(session, failures, candidates):
    errors = fm.check_debug_session(session)
    for event in failures:
        errors += fm.check_failure_event({k: v for k, v in event.items() if k not in ENVELOPE_KEYS})
    for candidate in candidates:
        errors += fm.check_causal_candidate_shape({k: v for k, v in candidate.items() if k not in ENVELOPE_KEYS})
    if errors:
        raise ValueError("; ".join(errors))


def view_for(root, target_profile=None, target_snapshot=None):
    """Manually registered fixture root/fixture.json -> display view (docs/62 9.3); None when unreadable.
    A different profile or snapshot returns a status with no rows; nothing is carried over."""
    import json
    from pathlib import Path
    try:
        data = json.loads((Path(root) / "fixture.json").read_text("utf-8"))
        session = data["session"]
        pin = (session["snapshotId"], session["profileId"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    meta = dict(fixtureId=data.get("fixtureId"), provenance=data.get("provenance", "unspecified"),
                snapshot=pin[0], profile=pin[1])
    if target_profile is not None and target_profile != pin[1]:
        return dict(meta, status="profile_mismatch", reason="fixture profile %r != requested %r" % (pin[1], target_profile))
    if target_snapshot is not None and target_snapshot != pin[0]:
        return dict(meta, status="snapshot_mismatch", reason="fixture snapshot %r != requested %r" % (pin[0], target_snapshot))
    try:
        _check_records(session, data["failures"], data["candidates"])
        view = build_view(session, data["failures"], data["mismatches"], data["candidates"])
    except (KeyError, ValueError) as error:
        return dict(meta, status="invalid", reason=str(error))
    return dict(meta, status="ok", **view)


def _comparison_refs(refs, model):
    """Resolve explicitly registered comparison anchors only against current sources."""
    if not isinstance(refs, dict) or model is None:
        return {}
    out = {}
    kinds = {'spec': {'spec'}, 'checker': {'uvm', 'test', 'rtl'}, 'rtl': {'rtl'}}
    for role, allowed in kinds.items():
        ref = refs.get(role)
        if (not isinstance(ref, str) or ref not in getattr(model, 'resolved', ())
                or ref in getattr(model, 'stale', ())):
            continue
        anchor = model.records.get(ref, {})
        artifact_id = anchor.get('artifact')
        artifact = model.records.get(artifact_id, {})
        if (anchor.get('kind') == 'Anchor' and artifact.get('artifactKind') in allowed
                and getattr(model, 'profile', None) in artifact.get('profiles', ())
                and artifact_id in model.sources and artifact_id not in getattr(model, 'stale', ())):
            out[role] = ref
    return out


def project_view(project, snapshot_id, profile_id, dependency_failure=None, dependency_limit=100, source_digest=None, model=None):
    """Read a registered project analysis. No simulator or external tool is invoked."""
    from sael.source.model_loader import safe_path
    from sael.source.preview_file import read_preview
    path = safe_path(Path(project), "analysis/failure-analysis.json")
    base = dict(snapshotId=snapshot_id, profileId=profile_id)
    if not path.is_file():
        return dict(base, status="unknown", reason="analysis_not_registered")
    try:
        raw, digest = read_preview(path)
        if source_digest is not None and source_digest != digest:
            return dict(base, status="rejected", reason="analysis_revision_changed")
        data = json.loads(raw)
        if data.get("kind") != "failure-analysis-candidate":
            raise ValueError("invalid kind")
        session, run = data["session"], data["run"]
        ok, reasons = check_freshness(dict(session, snapshotId=snapshot_id, profileId=profile_id), run)
        if session.get("snapshotId") != snapshot_id or session.get("profileId") != profile_id:
            return dict(base, status="rejected", reason="session_scope_mismatch")
        if not ok:
            return dict(base, status="rejected", reason=",".join(reasons))
        if not isinstance(data["failures"], list) or not isinstance(data["mismatches"], list) or not isinstance(data["candidates"], list):
            raise ValueError("invalid records")
        # The file is a single pinned run. Reject conflicting record scopes and preserve history separately.
        for record in data["failures"] + data["mismatches"] + data["candidates"]:
            if not isinstance(record, dict):
                raise ValueError("invalid record")
            if any(k in record and record[k] != session[k] for k in ("snapshotId", "profileId")):
                raise ValueError("record scope mismatch")
        _check_records(session, data["failures"], data["candidates"])
        view = build_view(session, data["failures"], data["mismatches"], data["candidates"])
        comparisons = data.get('comparisonRefs', {})
        if isinstance(comparisons, dict):
            for failure in view['reportedFailures']:
                failure['comparisonRefs'] = _comparison_refs(comparisons.get(failure.get('eventId')), model)
        if dependency_failure is not None:
            if type(dependency_limit) is not int or not 1 <= dependency_limit <= 1000:
                raise ValueError("invalid dependency limit")
            selected = [e for e in data["failures"] if e.get("id") == dependency_failure]
            edges = data.get("dependencyEdges")
            if len(selected) != 1 or not _in_run(selected[0], session) or not selected[0].get("instanceRef"):
                view["dependencyExploration"] = dict(status="unknown", reason="failure_not_resolved")
            elif not isinstance(edges, list) or len(edges) > 500000:
                view["dependencyExploration"] = dict(status="unknown", reason="dependency_graph_unavailable")
            else:
                result = upstream_slice(edges, selected[0]["instanceRef"], limit=dependency_limit)
                view["dependencyExploration"] = dict(status="ok", complete=result["complete"],
                    frontierCount=result["frontierCount"], bounds=result["bounds"],
                    paths=[dict(instanceRef=ref, path=path) for ref, path in result["paths"].items()])
        return dict(base, **view, status="ok", source="analysis/failure-analysis.json", sourceDigest=digest)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return dict(base, status="rejected", reason="invalid_analysis")
