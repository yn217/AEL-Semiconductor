"""Local analysis of explicitly supplied, privacy-limited GUI-028 observations."""
import math
import re
from collections import Counter, defaultdict

from . import usability_eval as evaluation
from .usability_design import analyze_design
from .usability_findings import analyze_findings


_KEY = ("participantId", "taskId", "condition")
_STATUSES = {"COMPLETED", "TIMEOUT", "ABORTED_BY_MISOPERATION", "ABORTED", "NOT_RUN"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}\Z")
_AOIS = {"target", "comparison", "condition", "evidence", "counterevidence", "decision", "warning", "feedback"}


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


def _gaze_summary(rows, assigned, attempts):
    """Aggregate supplied fixation intervals. Never return participant or interval records."""
    if not isinstance(rows, list):
        raise ValueError("Gaze observations must be a list")
    seen = set()
    groups = defaultdict(list)
    for row in rows:
        _fields(row, (*_KEY, "consent", "withdrawn", "durationMs", "calibration", "fixations"))
        key = _key(row)
        if key not in assigned or key in seen:
            raise ValueError("Duplicate or unassigned gaze observation")
        seen.add(key)
        if type(row.get("consent")) is not bool or type(row.get("withdrawn")) is not bool:
            raise ValueError("Explicit gaze consent and withdrawal status required")
        if not row["consent"] or row["withdrawn"]:
            groups[key[1:]].append(("excluded", None))
            continue
        if key not in attempts:
            raise ValueError("Gaze observation requires an attempt")
        duration = row.get("durationMs")
        calibration = row.get("calibration")
        _fields(calibration, ("status", "errorDegrees"))
        if not _number(duration) or duration == 0 or calibration.get("status") not in ("VALID", "FAILED", "NOT_RECORDED"):
            raise ValueError("Invalid gaze duration or calibration")
        if "errorDegrees" in calibration and not _number(calibration["errorDegrees"]):
            raise ValueError("Invalid calibration error")
        fixations = row.get("fixations")
        if not isinstance(fixations, list):
            raise ValueError("Fixations must be a list")
        previous_end = 0
        dwell = Counter()
        visits = Counter()
        first = {}
        previous_aoi = None
        transitions = 0
        for fixation in fixations:
            _fields(fixation, ("aoi", "startMs", "endMs"))
            aoi, start, end = (fixation.get(k) for k in ("aoi", "startMs", "endMs"))
            if aoi not in _AOIS or not _number(start) or not _number(end) or not previous_end <= start < end <= duration:
                raise ValueError("Invalid or overlapping AOI fixation")
            dwell[aoi] += end - start
            first.setdefault(aoi, start)
            if aoi != previous_aoi:
                visits[aoi] += 1
                transitions += previous_aoi is not None
            previous_aoi, previous_end = aoi, end
        if calibration["status"] != "VALID":
            groups[key[1:]].append((calibration["status"], None))
        else:
            groups[key[1:]].append(("VALID", dict(duration=duration, dwell=dwell, visits=visits,
                                                 first=first, transitions=transitions)))
    for key in sorted(assigned - seen):
        groups[key[1:]].append(("MISSING", None))
    result = []
    for (tid, condition), entries in sorted(groups.items()):
        valid = [metrics for status, metrics in entries if status == "VALID"]
        aoi_metrics = {}
        for aoi in sorted(_AOIS):
            aoi_metrics[aoi] = dict(dwellMs=sum(v["dwell"][aoi] for v in valid),
                visits=sum(v["visits"][aoi] for v in valid),
                revisits=sum(max(0, v["visits"][aoi] - 1) for v in valid),
                firstFixationMs=evaluation.summarize([v["first"][aoi] for v in valid if aoi in v["first"]]))
        result.append(dict(taskId=tid, condition=condition, statuses=dict(Counter(s for s, _ in entries)),
                           durationMs=sum(v["duration"] for v in valid),
                           missingMs=sum(v["duration"] - sum(v["dwell"].values()) for v in valid),
                           transitions=sum(v["transitions"] for v in valid), aoi=aoi_metrics))
    return result


def analyze(document):
    """Score assigned attempts and summarize observed measurements without exporting event rows.

    Missing attempts remain in the accuracy denominator. Provenance is declared by
    the supplier and is never independently verified by this function.
    """
    _fields(document, ("measurementType", "context", "tasks", "assignments", "attempts", "events", "comparison", "gaze", "design", "findings"))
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
        # Preserve the supplied record while scoring late completions as timeouts.
        # They must not enter completed-time comparisons or evidence denominators.
        scored = dict(row)
        if (row['status'] == 'COMPLETED' and 'time' in row and
                row['time']['total'] > tasks[key[1]]['time_limit_s']):
            scored['status'] = 'TIMEOUT'
        attempts[key] = scored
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
    quality = None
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
        # Score all assignments, including missing and aborted attempts. A faster
        # subset of completed work cannot establish a quality improvement.
        by_condition = {}
        for condition in (baseline, candidate):
            keys = [k for k in eligible if k[2] == condition]
            rows = [dict(attempts.get(k, {"status": "NOT_RUN"}), task=k[1]) for k in keys]
            by_condition[condition] = evaluation.aggregate(list(tasks.values()), rows)
        task_rows = defaultdict(list)
        for k in eligible:
            task_rows[k[1], k[2]].append(dict(attempts.get(k, {"status": "NOT_RUN"}), task=k[1]))
        by_task = {}
        for tid in sorted({k[1] for k in eligible}):
            by_task[tid] = {}
            for condition in (baseline, candidate):
                by_task[tid][condition] = evaluation.aggregate([tasks[tid]], task_rows[tid, condition])
        pairs = defaultdict(set)
        for participant, task, condition in eligible:
            pairs[participant, task].add(condition)
        unpaired = sum(len(conditions) != 2 for conditions in pairs.values())
        missing_evidence = sum(k not in attempts or attempts[k]["status"] != "COMPLETED" or
                               "evidence_viewed" not in attempts[k] for k in eligible)
        if (document["measurementType"] != "observed" or not eligible or unpaired or missing_evidence):
            outcome = "NOT_EVALUABLE"
        elif (evaluation.improvement_accepted(by_condition[baseline], by_condition[candidate]) and
              all(evaluation.improvement_accepted(scores[baseline], scores[candidate])
                  for scores in by_task.values())):
            outcome = "NO_REGRESSION_OBSERVED"
        else:
            outcome = "QUALITY_REGRESSION_OR_CRITICAL_ERROR"
        quality = dict(outcome=outcome, conditions=by_condition, tasks=by_task, unpairedAssignments=unpaired,
                       missingOrIncompleteEvidence=missing_evidence,
                       note="Descriptive quality check only; independent human acceptance is required.")
    design = None
    if "design" in document:
        if ("comparison" not in document or not isinstance(document["design"], dict) or
            any(document["design"].get(k) != document["comparison"].get(k) for k in ("baseline", "candidate"))):
            raise ValueError("Study design must match comparison conditions")
        design = analyze_design(document["design"], assigned, attempts, evaluation)
    gaze = _gaze_summary(document["gaze"], assigned, attempts) if "gaze" in document else None
    findings = analyze_findings(document.get('findings', []), tasks, context, document['measurementType'])
    return dict(measurementType=document["measurementType"], context=context, groups=results, gaze=gaze, findings=findings,
                pairedTimeComparison=comparison, qualityComparison=quality, studyDesign=design,
                interpretation="Declared observations only; no human acceptance or causal improvement is established.")
