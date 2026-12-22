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
    if solver_result in ("timeout", "unknown", "unsupported"):
        return "unknown"
    if budget_exhausted:
        return "deferred"
    return "expanded" if expanded else "pending"


def prune_candidate(*, state, assumptions_approved, monotone, query_digest, solver_version,
                    scope, descendants=None, source="spec"):
    """Descendant skipping is only a candidate: same approved assumptions and monotone added constraints."""
    if state not in STATES:
        raise ValueError("Unknown state")
    ok = (state == "proven_unsat" and assumptions_approved and monotone and source != "rtl"
          and bool(query_digest) and bool(solver_version))
    return dict(skipDescendants=ok, state=state,
                proof=dict(scope=scope, queryDigest=query_digest, solverVersion=solver_version,
                           descendants=None if descendants is None else str(descendants)),
                autoApproved=False, removesForbiddenStimulusCheck=False,
                reason=None if ok else "not_prunable")
