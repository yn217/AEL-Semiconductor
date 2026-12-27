"""Local analysis of explicitly supplied, privacy-limited GUI-028 observations."""
import math
import re
from collections import Counter, defaultdict

from . import usability_eval as evaluation


_KEY = ("participantId", "taskId", "condition")
_STATUSES = {"COMPLETED", "TIMEOUT", "ABORTED_BY_MISOPERATION", "ABORTED", "NOT_RUN"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _fields(row, allowed):
    if not isinstance(row, dict) or set(row) - set(allowed):
        raise ValueError("Unexpected fields in observation input")


def _key(row):
    if not all(isinstance(row.get(k), str) and _ID.fullmatch(row[k]) for k in _KEY):
        raise ValueError("Invalid observation identifier")
    # Require study-local pseudonyms, never names or email addresses.
    if not re.fullmatch(r"P[0-9]{2,12}", row["participantId"]):
        raise ValueError("Participant ID must be a study-local P-number")
    return tuple(row[k] for k in _KEY)


def analyze(document):
    """Score assigned attempts and summarize observed measurements without exporting event rows.

    Missing attempts remain in the accuracy denominator. Provenance is declared by
    the supplier and is never independently verified by this function.
    """
    _fields(document, ("measurementType", "context", "tasks", "assignments", "attempts", "events", "comparison"))
    if document.get("measurementType") not in ("observed", "synthetic"):
        raise ValueError("measurementType must be observed or synthetic")
    context = document.get("context")
    _fields(context, ("fixtureDigest", "guiBuild", "taskVersion", "scorer"))
    if not all(isinstance(context.get(k), str) and _ID.fullmatch(context[k])
               for k in ("fixtureDigest", "guiBuild", "taskVersion", "scorer")):
        raise ValueError("Study context identifiers required")
    for name in ("tasks", "assignments", "attempts", "events"):
        if not isinstance(document.get(name), list):
            raise ValueError("Study inputs must be lists")
    tasks = {}
    for task in document["tasks"]:
        if not isinstance(task, dict) or evaluation.validate_task(task):
            raise ValueError("Invalid independently reviewed task")
        tid = task["id"]
        if not isinstance(tid, str) or not _ID.fullmatch(tid) or tid in tasks:
            raise ValueError("Invalid or duplicate task ID")
        tasks[tid] = task
    assigned = set()
    for row in document["assignments"]:
        _fields(row, _KEY)
        key = _key(row)
        if key in assigned or key[1] not in tasks:
            raise ValueError("Duplicate or unknown assignment")
        assigned.add(key)
    attempts = {}
    for row in document["attempts"]:
        _fields(row, (*_KEY, "status", "decision", "evidence_viewed", "time"))
        key = _key(row)
        if key not in assigned or key in attempts or row.get("status") not in _STATUSES:
            raise ValueError("Duplicate, unassigned or invalid attempt")
        if "evidence_viewed" in row and type(row["evidence_viewed"]) is not bool:
            raise ValueError("evidence_viewed must be boolean")
        if row["status"] == "COMPLETED" and not isinstance(row.get("decision"), str):
            raise ValueError("Completed attempt requires a decision")
        if "decision" in row and row["decision"] not in (
                *tasks[key[1]]["oracle"]["accept"], *tasks[key[1]]["forbidden"], "OTHER", None):
            raise ValueError("Decision must be a task code or OTHER")
        if "time" in row:
            timing = row["time"]
            _fields(timing, (*evaluation.TIME_PARTS, "total"))
            if set(timing) != {*evaluation.TIME_PARTS, "total"} or not all(_number(v) for v in timing.values()):
                raise ValueError("Invalid time measurement")
            if "error" in evaluation.split_time(row):
                raise ValueError("Time components must sum to total")
        attempts[key] = row
    events = defaultdict(list)
    for row in document["events"]:
        _fields(row, (*_KEY, "kind", "amount", "durationMs"))
        key = _key(row)
        if key not in attempts or row.get("kind") not in evaluation.OP_COUNTERS:
            raise ValueError("Unassigned event or unknown operation kind")
        if any(not _number(row[k]) for k in ("amount", "durationMs") if k in row):
            raise ValueError("Invalid operation measurement")
        events[key].append(row)
    groups = defaultdict(list)
    for key in sorted(assigned):
        groups[(key[1], key[2])].append(key)
    results = []
    for (tid, condition), keys in sorted(groups.items()):
        rows = [dict(attempts.get(k, {"status": "NOT_RUN"}), task=tid) for k in keys]
        times = [evaluation.split_time(attempts[k]) for k in keys
                 if k in attempts and attempts[k]["status"] == "COMPLETED" and "time" in attempts[k]]
        measured_events = [event for k in keys for event in events[k]]
        results.append(dict(taskId=tid, condition=condition, **evaluation.aggregate([tasks[tid]], rows),
                            statuses=dict(Counter(row["status"] for row in rows)),
                            completedTimeSeconds=evaluation.summarize([t["total"] for t in times]),
                            timePartsSeconds={p: evaluation.summarize([t[p] for t in times])
                                              for p in evaluation.TIME_PARTS},
                            operationMeasuredAttempts=sum(bool(events[k]) for k in keys),
                            operations=evaluation.operation_metrics(measured_events) if measured_events else None))
    comparison = None
    if "comparison" in document:
        settings = document["comparison"]
        _fields(settings, ("baseline", "candidate"))
        baseline, candidate = settings.get("baseline"), settings.get("candidate")
        if not all(isinstance(x, str) and _ID.fullmatch(x) for x in (baseline, candidate)) or baseline == candidate:
            raise ValueError("Distinct comparison conditions required")
        eligible = [k for k in assigned if k[2] in (baseline, candidate)]
        measurements = [dict(participantId=k[0], taskId=k[1], condition=k[2],
                             value=attempts[k]["time"]["total"]) for k in eligible
                        if k in attempts and attempts[k]["status"] == "COMPLETED" and "time" in attempts[k]]
        comparison = evaluation.paired_comparison(measurements, baseline, candidate)
        comparison["assignedAttempts"] = len(eligible)
        comparison["unmeasuredOrIncompleteAttempts"] = len(eligible) - len(measurements)
    return dict(measurementType=document["measurementType"], context=context, groups=results,
                pairedTimeComparison=comparison,
                interpretation="Declared observations only; no human acceptance or causal improvement is established.")
