"""GUI-013 section 5: verification plan coverage as set arithmetic over obligations."""

DENOMINATOR_STATES = ("FIXED", "PROVISIONAL", "UNKNOWN")


def _ratio(num, den):
    return None if den == 0 else num / den


def obligations_by_status(patterns, valid=("draft", "reviewed", "approved"), approved=("approved",)):
    """Union of obligations covered by patterns (1:N / N:M); pattern count is irrelevant."""
    planned, approved_set = set(), set()
    for p in patterns:
        if p.get("status") in valid:
            planned.update(p.get("obligations", ()))
        if p.get("status") in approved:
            approved_set.update(p.get("obligations", ()))
    return planned, approved_set


def compute(expected, planned, approved, excluded, denominator_state="FIXED"):
    if denominator_state not in DENOMINATOR_STATES:
        raise ValueError("unknown denominator state: " + str(denominator_state))
    E, P, A, X = set(expected), set(planned), set(approved), set(excluded)
    overlap = sorted((A & X) & E)
    planned_in = E & P
    approved_in = E & A
    excluded_in = (E & X) - A
    n = len(E)
    unknown = denominator_state == "UNKNOWN"
    warnings = []
    if overlap:
        warnings.append("approved and excluded overlap: counted once as approved")
    if denominator_state == "PROVISIONAL":
        warnings.append("denominator is provisional")
    if unknown:
        warnings.append("denominator unknown: ratios withheld")
    if n == 0 and not unknown:
        warnings.append("zero denominator: ratios undefined")
    return dict(
        denominatorState=denominator_state,
        denominator=None if unknown else n,
        planned=len(planned_in),
        approved=len(approved_in),
        excluded=len(excluded_in),
        plannedRatio=None if unknown else _ratio(len(planned_in), n),
        approvedRatio=None if unknown else _ratio(len(approved_in), n),
        unplanned=sorted(E - P),
        remaining=sorted(E - (A | X)),
        exclusionOverlap=overlap,
        warnings=warnings,
    )


def matrix(expected_by_row, patterns):
    """Per-row coverage over the original (unfiltered) denominator of each row."""
    planned, approved = obligations_by_status(patterns)
    return {row: compute(ids, planned, approved, ()) for row, ids in expected_by_row.items()}


def aggregate(expected_by_row, patterns, rows):
    """Row aggregate is a set union, never a sum of per-row counts."""
    union = set().union(*(set(expected_by_row[r]) for r in rows)) if rows else set()
    planned, approved = obligations_by_status(patterns)
    return compute(union, planned, approved, ())
