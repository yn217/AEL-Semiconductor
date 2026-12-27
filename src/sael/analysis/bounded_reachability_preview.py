"""Read-only §8.4 projection of the existing finite-domain reachability engine.

The solver's sat/unsat vocabulary is retained in solverResult. The projection
only describes reachability within the supplied bound and model.
"""
from .solver_reachability import run_task


def preview_reachability(task, expressions, models, cancel=None):
    """Evaluate a snapshot-bound reachability task without changing its model."""
    if not isinstance(task, dict) or task.get("kind") != "reachability":
        return {"status": "unknown", "witness": None, "reason": "REACHABILITY_TASK_REQUIRED",
                "solverResult": None}
    result = run_task(task, expressions, models, cancel=cancel)
    status = "unknown"
    if result["assumptionStatus"] == "consistent":
        if result["status"] == "sat" and result.get("witness"):
            status = "witness"
        elif result["status"] == "unsat":
            status = "bounded_no_witness"
    return {"status": status, "witness": result.get("witness") if status == "witness" else None,
            "bound": task.get("bound"), "snapshotId": task.get("snapshotId"),
            "profileId": task.get("profileId"), "solverResult": result,
            "scope": "bounded", "executionEvidence": False}
