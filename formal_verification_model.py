"""Candidate data model for docs/60 section 9.1 (ProofTask, Assumption, ProofResult)."""
import json
from pathlib import Path

NORMALIZED_STATUSES = ("proven", "bounded_no_cex", "falsified", "unknown", "timeout", "error", "canceled")

TASK_REQUIRED = ("propertyRef", "instanceRef", "snapshotId", "profileId", "engine", "modelDigest",
                 "assumptionRefs", "cutpointRefs", "blackboxRefs", "initialStateRef", "timeLimit")
TASK_OPTIONAL = ("bound",)
ASSUMPTION_REQUIRED = ("expressionRef", "sourceAnchors", "origin", "reviewRef")
RESULT_REQUIRED = ("taskRef", "toolStatus", "normalizedStatus", "proofScope", "diagnostics")
RESULT_OPTIONAL = ("depth", "counterexampleRef", "proofArtifactRef")
# Field names that exist only in docs/91 SolverTask / SolverResult, never in docs/60 ProofTask / ProofResult.
SOLVER_TASK_MARKERS = ("kind", "queryExprRef", "transitionModelRef", "timeoutMs", "resourceLimit", "adapterVersion")
SOLVER_RESULT_MARKERS = ("taskId", "scope", "assumptionStatus", "witness", "elapsedMs", "inputDigest", "solverVersion")
TASK_LISTS = ("assumptionRefs", "cutpointRefs", "blackboxRefs")


def _nonempty_str(v):
    return isinstance(v, str) and bool(v.strip())


def _nonneg_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _pos_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < float("inf")


def _shape(obj, required, optional, kind):
    if not isinstance(obj, dict):
        return [f"{kind}: object required"]
    errs = [f"{kind}.{k}: required" for k in required if k not in obj]
    errs += [f"{kind}.{k}: unknown field" for k in obj if k not in required and k not in optional]
    return errs


def is_solver_task(obj):
    return isinstance(obj, dict) and any(k in obj for k in SOLVER_TASK_MARKERS)


def is_solver_result(obj):
    return isinstance(obj, dict) and any(k in obj for k in SOLVER_RESULT_MARKERS)


def validate_task(task):
    if is_solver_task(task):
        return ["ProofTask: docs/91 condition solver task is not a ProofTask"]
    errs = _shape(task, TASK_REQUIRED, TASK_OPTIONAL, "ProofTask")
    if errs:
        return errs
    for k in TASK_REQUIRED:
        if k in TASK_LISTS:
            v = task[k]
            if not isinstance(v, list) or not all(_nonempty_str(x) for x in v):
                errs.append(f"ProofTask.{k}: array of non-empty strings required")
            elif len(set(v)) != len(v):
                errs.append(f"ProofTask.{k}: duplicate refs")
        elif k == "timeLimit":
            if not _pos_number(task[k]):
                errs.append("ProofTask.timeLimit: positive number required")
        elif not _nonempty_str(task[k]):
            errs.append(f"ProofTask.{k}: non-empty string required")
    if "bound" in task and not _nonneg_int(task["bound"]):
        errs.append("ProofTask.bound: non-negative integer required")
    return errs


def validate_assumption(a):
    errs = _shape(a, ASSUMPTION_REQUIRED, (), "Assumption")
    if errs:
        return errs
    for k in ("expressionRef", "origin", "reviewRef"):
        if not _nonempty_str(a[k]):
            errs.append(f"Assumption.{k}: non-empty string required")
    sa = a["sourceAnchors"]
    if not isinstance(sa, list) or not sa or not all(_nonempty_str(x) for x in sa):
        errs.append("Assumption.sourceAnchors: non-empty array of non-empty strings required")
    return errs


def validate_result(r):
    if is_solver_result(r):
        return ["ProofResult: docs/91 condition solver result is not an external proof result"]
    errs = _shape(r, RESULT_REQUIRED, RESULT_OPTIONAL, "ProofResult")
    if errs:
        return errs
    for k in ("taskRef", "toolStatus", "proofScope"):
        if not _nonempty_str(r[k]):
            errs.append(f"ProofResult.{k}: non-empty string required")
    if r["normalizedStatus"] not in NORMALIZED_STATUSES:
        errs.append("ProofResult.normalizedStatus: not one of " + "/".join(NORMALIZED_STATUSES))
    if not isinstance(r["diagnostics"], list) or not all(isinstance(x, str) for x in r["diagnostics"]):
        errs.append("ProofResult.diagnostics: array of strings required")
    for k in ("counterexampleRef", "proofArtifactRef"):
        if k in r and not _nonempty_str(r[k]):
            errs.append(f"ProofResult.{k}: non-empty string required")
    if "depth" in r and not _nonneg_int(r["depth"]):
        errs.append("ProofResult.depth: non-negative integer required")
    if r["normalizedStatus"] == "bounded_no_cex" and "depth" not in r:
        errs.append("ProofResult.depth: required for bounded_no_cex")
    return errs


def check_result_for_task(task, task_ref, result, snapshot_id=None, profile_id=None):
    errs = validate_task(task) + validate_result(result)
    if errs:
        return errs
    if result["taskRef"] != task_ref:
        errs.append("ProofResult.taskRef: does not match task")
    if result["normalizedStatus"] == "bounded_no_cex" and "bound" in task and result["depth"] > task["bound"]:
        errs.append("ProofResult.depth: exceeds ProofTask.bound")
    if snapshot_id is not None and task["snapshotId"] != snapshot_id:
        errs.append("ProofTask.snapshotId: differs from the requested snapshot")
    if profile_id is not None and task["profileId"] != profile_id:
        errs.append("ProofTask.profileId: differs from the requested profile")
    return errs


def same_scope(task_a, task_b):
    return task_a.get("snapshotId") == task_b.get("snapshotId") and task_a.get("profileId") == task_b.get("profileId")


def effective_status(task, task_ref, result, snapshot_id=None, profile_id=None):
    """Invalid, mismatched or other-snapshot/profile input yields 'unknown', never a decided value."""
    if check_result_for_task(task, task_ref, result, snapshot_id, profile_id):
        return "unknown"
    return result["normalizedStatus"]


def is_unbounded_proof(result):
    """Only 'proven' is an unbounded guarantee; bounded_no_cex and undecided statuses are not."""
    return isinstance(result, dict) and result.get("normalizedStatus") == "proven" and not validate_result(result)


def load_candidate(path):
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        return doc, ["document: object required"]
    errs = [f"{key}: docs/91 solver data is not accepted here" for key in ("solverTasks", "solverResults") if key in doc]
    for key, fn in (("tasks", validate_task), ("assumptions", validate_assumption), ("results", validate_result)):
        items = doc.get(key, [])
        if not isinstance(items, list):
            errs.append(f"{key}: array required")
            continue
        for i, it in enumerate(items):
            errs += [f"{key}[{i}] {e}" for e in fn(it)]
    return doc, errs
