"""Candidate regression-management types (docs/63 9.1). Not part of record.schema v1.

Fields the spec leaves open (seedPolicy, runnerPolicy, diagnostics, targetKey
format) are kept as given and never interpreted.
"""
from datetime import datetime

EXECUTION_STATUSES = ("queued", "running", "completed", "infra_error", "timeout", "canceled", "not_run")
PLAN_FIELDS = ("id", "revision", "snapshotId", "profileRefs", "testRefs", "seedPolicy", "requiredTargets", "runnerPolicy")
TARGET_FIELDS = ("testRef", "profileId", "seed", "compileDigest", "runOptionsDigest")
ATTEMPT_REQUIRED = ("attemptId", "targetKey", "start", "executionStatus", "diagnostics")
ATTEMPT_OPTIONAL = ("runId", "retryOf", "end", "exitCode", "manifestRef")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _time(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else None
    except ValueError:
        return None


def _unknown(item, allowed, label, errors):
    for key in item:
        if key not in allowed:
            errors.append(f"{label}: unknown field {key}")


def validate_target(target, label="target"):
    if not isinstance(target, dict):
        return [f"{label}: not an object"]
    errors = [f"{label}: missing or invalid {k}" for k in TARGET_FIELDS
              if k != "seed" and not _text(target.get(k))]
    seed = target.get("seed")
    if isinstance(seed, bool) or not isinstance(seed, (int, str)) or seed == "":
        errors.append(f"{label}: missing or invalid seed")
    _unknown(target, TARGET_FIELDS, label, errors)
    return errors


def validate_plan(plan):
    """Return a list of errors; an empty list means the plan is well formed."""
    if not isinstance(plan, dict):
        return ["plan: not an object"]
    errors = [f"plan: missing {k}" for k in PLAN_FIELDS if k not in plan]
    _unknown(plan, PLAN_FIELDS, "plan", errors)
    for key in ("id", "snapshotId"):
        if key in plan and not _text(plan[key]):
            errors.append(f"plan: invalid {key}")
    if "revision" in plan and (isinstance(plan["revision"], bool) or not isinstance(plan["revision"], (int, str))
                               or plan["revision"] == ""):
        errors.append("plan: invalid revision")
    for key in ("profileRefs", "testRefs"):
        value = plan.get(key)
        if key in plan and (not isinstance(value, list) or not value or not all(_text(v) for v in value)
                            or len(set(value)) != len(value)):
            errors.append(f"plan: {key} must be a non-empty list of unique ids")
    for key in ("seedPolicy", "runnerPolicy"):
        if key in plan and not isinstance(plan[key], (dict, str)):
            errors.append(f"plan: invalid {key}")
    targets = plan.get("requiredTargets")
    if "requiredTargets" in plan and not isinstance(targets, list):
        errors.append("plan: requiredTargets must be a list")
    elif targets:
        seen = set()
        profiles = {p for p in plan["profileRefs"] if _text(p)} if isinstance(plan.get("profileRefs"), list) else None
        tests = {t for t in plan["testRefs"] if _text(t)} if isinstance(plan.get("testRefs"), list) else None
        for i, target in enumerate(targets):
            label = f"requiredTargets[{i}]"
            bad = validate_target(target, label)
            errors += bad
            if bad:
                continue
            if profiles is not None and target["profileId"] not in profiles:
                errors.append(f"{label}: profile not in profileRefs")
            if tests is not None and target["testRef"] not in tests:
                errors.append(f"{label}: test not in testRefs")
            key = tuple(target[k] for k in TARGET_FIELDS)
            if key in seen:
                errors.append(f"{label}: duplicate target")
            seen.add(key)
    return errors


def validate_attempts(attempts, target_keys=None):
    """Check attempts as a set. target_keys, when given, are the known targetKey values."""
    errors, ids, run_ids = [], {}, {}
    if not isinstance(attempts, list):
        return ["attempts: not a list"]
    for i, item in enumerate(attempts):
        label = f"attempts[{i}]"
        if not isinstance(item, dict):
            errors.append(f"{label}: not an object")
            continue
        errors += [f"{label}: missing {k}" for k in ATTEMPT_REQUIRED if k not in item]
        _unknown(item, ATTEMPT_REQUIRED + ATTEMPT_OPTIONAL, label, errors)
        for key in ("attemptId", "targetKey"):
            if key in item and not _text(item[key]):
                errors.append(f"{label}: invalid {key}")
        if item.get("executionStatus", "queued") not in EXECUTION_STATUSES:
            errors.append(f"{label}: invalid executionStatus")
        if "diagnostics" in item and not isinstance(item["diagnostics"], list):
            errors.append(f"{label}: diagnostics must be a list")
        start, end = _time(item.get("start")), _time(item.get("end")) if "end" in item else None
        if "start" in item and start is None:
            errors.append(f"{label}: invalid start")
        if "end" in item and end is None:
            errors.append(f"{label}: invalid end")
        if start and end and ((end.tzinfo is None) != (start.tzinfo is None) or end < start):
            errors.append(f"{label}: end before start or mixed timezone")
        if "exitCode" in item and (isinstance(item["exitCode"], bool) or not isinstance(item["exitCode"], int)):
            errors.append(f"{label}: invalid exitCode")
        for key in ("runId", "manifestRef"):
            if key in item and not _text(item[key]):
                errors.append(f"{label}: invalid {key}")
        if target_keys is not None and _text(item.get("targetKey")) and item["targetKey"] not in target_keys:
            errors.append(f"{label}: unknown targetKey")
        aid = item.get("attemptId")
        if _text(aid):
            if aid in ids:
                errors.append(f"{label}: duplicate attemptId {aid}")
            ids[aid] = item
        rid = item.get("runId")
        if _text(rid):
            if rid in run_ids:
                errors.append(f"{label}: runId reused {rid}")
            run_ids[rid] = aid
    cyclic = _retry_cycles(ids)
    for aid, item in ids.items():
        parent = item.get("retryOf")
        if "retryOf" not in item:
            continue
        if not _text(parent) or parent not in ids:
            errors.append(f"attempt {aid}: retryOf unknown {parent}")
        elif aid in cyclic:
            errors.append(f"attempt {aid}: retry cycle")
        elif ids[parent].get("targetKey") != item.get("targetKey"):
            errors.append(f"attempt {aid}: retryOf has different targetKey")
    return errors


def _retry_cycles(ids):
    """Resolve each parent chain once, including attempts leading into a cycle."""
    resolved, cyclic = set(), set()
    for start in ids:
        if start in resolved:
            continue
        path, cur = set(), start
        while _text(cur) and cur in ids and cur not in resolved and cur not in path:
            path.add(cur)
            cur = ids[cur].get("retryOf")
        if _text(cur) and (cur in path or cur in cyclic):
            cyclic.update(path)
        resolved.update(path)
    return cyclic


def derive_verdict(attempt, runs, required=None):
    """Verification verdict derived only from EvidenceRun checkpoint results.

    executionStatus and exitCode are never consulted. Without a matching run
    with results the verdict is "unknown"; unevaluated checkpoints give "incomplete".
    required lists "patternId/checkpointId" keys that must each have a result.
    """
    matches = [r for r in runs if attempt.get("runId") and r.get("runId") == attempt["runId"]]
    if len(matches) != 1 or not matches[0].get("results"):
        return dict(verdict="unknown", reason="no unique EvidenceRun with results", statuses={})
    run = matches[0]
    if str(run.get("provenance", "")).lower().strip() in ("demo", "synthetic", "not_run"):
        return dict(verdict="unknown", reason="non-execution evidence", statuses={})
    if any(attempt.get(k) is not None and run.get(k) != attempt[k] for k in ("snapshotId", "profileId")):
        return dict(verdict="unknown", reason="evidence scope mismatch", statuses={})
    statuses = {}
    for r in run["results"]:
        key = f'{r["patternId"]}/{r["checkpointId"]}'
        if key in statuses:
            return dict(verdict="unknown", reason="duplicate checkpoint result", statuses={})
        statuses[key] = r["status"]
    values = set(statuses.values())
    missing = [k for k in (required or ()) if k not in statuses]
    verdict = "fail" if "fail" in values else "pass" if values == {"pass"} and not missing else "incomplete"
    return dict(verdict=verdict, reason="derived from checkpoint results", statuses=statuses)
