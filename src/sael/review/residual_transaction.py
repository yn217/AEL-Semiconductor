"""Residual-transaction ledger for finite traces (EXT-135 candidate, docs/residual-transaction-drain-contract.md).

Per scope/epoch: initial_pending + accepted = completed + aborted + cancelled + residual.
Accepted-but-incomplete and cancelled are separate classes; a clean end of test never
passes a case that still has residual transactions.
"""

_KEYS = ("initialPending", "accepted", "completed", "aborted", "cancelled", "residual")


def check_ledger(scope, epoch=None, quiescence_observed=None, test_status=None, **counts):
    """Return a ResidualFinding-like dict. Status: pass/fail/unknown/aborted."""
    base = dict(scopeDigest=scope, epoch=epoch, kind="pending_transaction", observations=None,
                testStatus=test_status)
    vals = {}
    for key in _KEYS:
        value = counts.get(key)
        if value is None:
            base.update(status="unknown", reason=f"missing {key}", missingEvidence=[key])
            return base
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            base.update(status="unknown", reason=f"invalid {key}", missingEvidence=[key])
            return base
        vals[key] = value
    base["observations"] = vals
    lhs = vals["initialPending"] + vals["accepted"]
    rhs = vals["completed"] + vals["aborted"] + vals["cancelled"] + vals["residual"]
    if lhs != rhs:
        base.update(kind="ledger_mismatch", status="fail", reason=f"conservation {lhs} != {rhs}")
    elif vals["residual"]:
        base.update(status="fail", reason=f"{vals['residual']} accepted transaction(s) not terminated")
    elif test_status in ("fail", "failed", "error"):
        base.update(status="fail", reason="test execution failed")
    elif test_status not in (None, "success", "pass"):
        base.update(status="unknown", reason="test execution not confirmed")
    elif quiescence_observed is not True:
        base.update(status="unknown", reason="quiescence not observed",
                    missingEvidence=["quiescence"])
    elif vals["aborted"] or vals["cancelled"]:
        base.update(status="aborted", reason="ended with abort/cancel; not normal completion")
    else:
        base.update(status="pass", reason="all accepted transactions completed")
    return base


def aggregate(findings):
    """Fail wins; any non-pass keeps the case from passing."""
    states = [f["status"] for f in findings]
    for state in ("fail", "unknown", "aborted", "pending"):
        if state in states:
            return state
    if not states:
        return "not_run"
    return "pass" if all(state == "pass" for state in states) else "unknown"
