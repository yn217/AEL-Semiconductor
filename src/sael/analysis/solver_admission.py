"""EXT-91 scoped admission gate for the existing bounded solver.

Approval references must be supplied by a trusted caller. This gate does not
select an SMT product or turn manual evidence into a solver result.
"""
from sael.analysis import solver_target


def admit_target(task, *, active_snapshot, active_profile, approved_declarations, approved_assumptions=()):
    issues = []
    if not active_snapshot or not active_profile or (
        task.get("snapshotId"), task.get("profileId")
    ) != (active_snapshot, active_profile):
        issues.append(dict(code="SCOPE_MISMATCH", status="unknown"))
    # The trusted registry binds approval to declaration content, not just an ID.
    approvals = approved_declarations if isinstance(approved_declarations, dict) else {}
    assumption_approvals = frozenset(approved_assumptions)
    for assumption in task.get("assumptions", []):
        if assumption.get("reviewState") == "approved" and assumption.get("id") not in assumption_approvals:
            issues.append(dict(code="ASSUMPTION_UNAPPROVED", status="unknown", assumption=assumption.get("id")))
    for name, variable in (task.get("variables") or {}).items():
        ref = variable.get("declarationRef") if isinstance(variable, dict) else None
        approved = approvals.get(ref) if isinstance(ref, str) else None
        if not isinstance(approved, dict) or approved != {k: v for k, v in variable.items() if k != 'declarationRef'}:
            issues.append(dict(code="DECLARATION_UNAPPROVED", status="unknown", variable=name))
        elif (approved.get('reviewState') != 'approved' or approved.get('state') != 'two'
              or (approved.get('type') == 'Bits' and type(approved.get('signed')) is not bool)):
            issues.append(dict(code="DECLARATION_INCOMPLETE", status="unknown", variable=name))
    classification = solver_target.classify_task(task)
    issues.extend(classification["issues"])
    status = next((s for s in ("unsupported", "unknown") if any(
        issue["status"] == s for issue in issues)), "supported")
    return dict(status=status, issues=issues,
                excludedAssumptions=classification["excludedAssumptions"])


def solve_approved_target(task, **scope):
    admission = admit_target(task, **scope)
    if admission["status"] != "supported":
        return dict(status=admission["status"], scope="bounded", witness=None,
                    diagnostics=admission["issues"], assumptionStatus="unknown")
    return solver_target.solve_in_scope(task)
