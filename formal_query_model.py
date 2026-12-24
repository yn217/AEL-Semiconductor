"""GUI-018 candidate model: formal query result interpretation, assumption gating, translation audit, coverage.

Pure functions, nothing is executed. Meaning follows the issue text (sections 2, 3, 4, 7); solver results are
never promoted to whole-spec correctness, and undecided results are never treated as PASS.
"""
RESULTS = ("SAT", "UNSAT", "UNKNOWN", "TIMEOUT", "ERROR", "CANCELED", "NOT_RUN")
DECIDED = ("SAT", "UNSAT")
# kind -> (meaning if SAT, meaning if UNSAT or None when UNSAT is not a defined conclusion)
KINDS = {
    "assumption_consistency": ("assumptions satisfiable", "assumptions contradictory"),
    "reachability": ("condition satisfiable in model", None),
    "overlap": ("overlap candidate; compare with exclusivity requirement", None),
    "coverage_gap": ("uncovered condition candidate", None),
    "forbidden": ("forbidden state satisfiable candidate", None),
    "effect_conflict": ("conflict candidate; consider priority rules", None),
    "equivalence": ("difference found", "equivalent within model and scope"),
    "boundary": ("boundary violation candidate", None),
    "state_reach": ("reachable within bound k", None),
    "safety_bmc": ("counterexample within bound", "no counterexample within bound"),
    "assertion_nonvacuity": ("antecedent satisfiable; not executed", None),
    "change_diff": ("difference example; mapping assumptions required", None),
}
ABSTRACTIONS = ("EXACT", "CONSERVATIVE_OVERAPPROX", "UNDERAPPROX", "ASSUMED", "UNSUPPORTED", "UNKNOWN")


def interpret(kind, result, bound=None, assumptions_consistent=None):
    """Return dict(meaning, valid, unbounded). valid=False means the result must not be used as evidence."""
    if kind not in KINDS:
        raise ValueError("unknown kind: " + str(kind))
    if result not in RESULTS:
        raise ValueError("unknown result: " + str(result))
    out = dict(kind=kind, result=result, meaning="undecided", valid=False, unbounded=False)
    if result not in DECIDED:
        return out
    if kind != "assumption_consistency" and assumptions_consistent is not True:
        out["meaning"] = "assumption consistency not established; result not valid"
        return out
    sat_text, unsat_text = KINDS[kind]
    if result == "SAT":
        out.update(meaning=sat_text, valid=True)
    elif unsat_text is None:
        out["meaning"] = "UNSAT has no defined conclusion for this kind"
        return out
    else:
        out.update(meaning=unsat_text, valid=True)
    if kind in ("safety_bmc", "state_reach"):
        if not isinstance(bound, int) or isinstance(bound, bool) or bound < 0:
            out.update(valid=False, meaning="bound required for bounded check")
        else:
            out["bound"] = bound
    return out


def audit_translation(entries):
    """Entries: dicts with anchor, construct, method, reason. Returns (errors, unsupported anchors)."""
    errs, unsupported = [], []
    for i, e in enumerate(entries):
        if not isinstance(e, dict) or not e.get("anchor") or not e.get("construct"):
            errs.append(f"entries[{i}]: anchor and construct required")
            continue
        m = e.get("method")
        if m not in ABSTRACTIONS:
            errs.append(f"entries[{i}]: method not one of {'/'.join(ABSTRACTIONS)}")
        elif m in ("UNSUPPORTED", "UNKNOWN", "ASSUMED") and not e.get("reason"):
            errs.append(f"entries[{i}]: reason required for {m}")
        if m == "UNSUPPORTED":
            unsupported.append(e["anchor"])
    return errs, unsupported


def proof_applicability(entries):
    """An over-approximation witness may be spurious (replay needed); under-approximation voids a no-violation proof."""
    methods = {e.get("method") for e in entries}
    if methods & {"UNSUPPORTED", "UNKNOWN", "ASSUMED"}:
        return dict(proof="not_applicable", witness="needs_replay")
    return dict(proof="not_applicable" if "UNDERAPPROX" in methods else "ok",
                witness="needs_replay" if "CONSERVATIVE_OVERAPPROX" in methods else "ok")


def coverage(expected, valid, approved, excluded):
    """E=expected, V=valid, A=approved, X=excluded id lists. Remaining is E-(A|X); denominator stays E."""
    E, V, A, X = set(expected), set(valid), set(approved), set(excluded)
    n = len(E)
    return dict(denominator=n, processed=len(V & E), approved=len(A & E), excluded=len(X & E),
                remaining=sorted(E - (A | X)),
                processedRate=None if n == 0 else len(V & E) / n,
                approvedRate=None if n == 0 else len(A & E) / n)
