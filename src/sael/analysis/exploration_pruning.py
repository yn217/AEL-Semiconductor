"""Branch states, priority order and prune candidates (docs/condition-partition-exploration-contract §5).

Pure functions. A prune candidate is never an approval of reachability or exclusion.
"""
STATES = ("pending", "expanded", "structural_invalid", "proven_unsat", "unknown", "deferred")
PRIORITY = ("explicit_requirement", "reset_error_intervention", "shared_resource_conflict",
            "priority_rule", "other")


def order_branches(branches):
    """branches: [{key, category}]. Execution order only; ties by stable key."""
    for b in branches:
        if b.get("category") not in PRIORITY or not isinstance(b.get("key"), str):
            raise ValueError("Invalid branch")
    return sorted(branches, key=lambda b: (PRIORITY.index(b["category"]), b["key"]))


def classify(*, structurally_valid=True, inputs_complete=True, solver_result=None, budget_exhausted=False,
             expanded=False):
    if not structurally_valid:
        return "structural_invalid"
    if not inputs_complete:
        return "unknown"
    if solver_result == "unsat":
        return "proven_unsat"
    if solver_result is not None:
        return "unknown"
    if budget_exhausted:
        return "deferred"
    return "expanded" if expanded else "pending"


def prune_candidate(*, state, assumptions_approved, monotone, query_digest, solver_version,
                    scope, descendants=None, source="spec"):
    """Descendant skipping is only a candidate: same approved assumptions and monotone added constraints."""
    if state not in STATES:
        raise ValueError("Unknown state")
    ok = (state == "proven_unsat" and assumptions_approved is True and monotone is True
          and source in ("spec", "approved_model")
          and isinstance(query_digest, str) and bool(query_digest.strip())
          and isinstance(solver_version, str) and bool(solver_version.strip()))
    return dict(skipDescendants=ok, state=state,
                proof=dict(scope=scope, queryDigest=query_digest, solverVersion=solver_version,
                           descendants=None if descendants is None else str(descendants)),
                autoApproved=False, removesForbiddenStimulusCheck=False,
                reason=None if ok else "not_prunable")


def evaluate_prefix(task, constraints, *, source, descendants=None, execute=None):
    """Evaluate a conjunctive prefix with the versioned solver adapter.

    Descendants of this prefix may only add conjuncts under the same task scope.
    A result is a pruning candidate and never an approved exclusion.
    """
    from . import solver_task_adapter

    if not isinstance(constraints, list) or not constraints:
        raise ValueError("A non-empty prefix constraint list is required")
    if source not in ("spec", "approved_model", "rtl"):
        raise ValueError("Unknown constraint source")
    query = constraints[0] if len(constraints) == 1 else dict(op="and", args=constraints)
    request = dict(task, kind="satisfiability", terms=dict(condition=query))
    result = (execute or solver_task_adapter.execute)(request)
    status = result.get("status")
    state = "pending" if status == "sat" else "proven_unsat" if status == "unsat" else "unknown"
    if result.get("assumptionStatus") != "consistent":
        state = "unknown"
    scope = {key: request.get(key) for key in ("snapshotId", "profileId", "modelDigest", "adapterVersion")}
    if not all(isinstance(value, str) and value.strip() for value in scope.values()):
        state = "unknown"
    candidate = prune_candidate(state=state, assumptions_approved=result.get("assumptionStatus") == "consistent",
                                monotone=True, query_digest=result.get("inputDigest"),
                                solver_version=result.get("solverVersion"), scope=scope,
                                descendants=descendants, source=source)
    return dict(state=state, solverResult=result, candidate=candidate)
