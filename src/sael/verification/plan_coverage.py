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


def expectation_defined(value):
    return isinstance(value, str) and value.strip().casefold() not in (
        '', 'tbd', 'tbc', 'todo', '未定', '未確定')


def preconditions_defined(pattern):
    """An empty list means no declared preconditions; a placeholder is unresolved."""
    conditions = pattern.get("preconditions", [])
    return isinstance(conditions, list) and all(
        isinstance(item, dict) and expectation_defined(item.get("text")) for item in conditions)


def planned_obligation_refs(pattern, obligations):
    """Explicit, scoped links with a usable checkpoint; never infer from RTL."""
    if not preconditions_defined(pattern):
        return set()
    stimuli = {s['id'] for s in pattern.get('stimulus', [])
               if expectation_defined(s.get('event')) and expectation_defined(s.get('action'))
               and type(s.get('repeat')) is int and s['repeat'] > 0}
    requirements = set(pattern.get('requirements', []))
    viewpoints = set(pattern.get('viewpoints', []))
    refs = set()
    for cp in pattern.get('expected', []):
        if not (cp.get('stimulusRef') in stimuli and expectation_defined(cp.get('timing'))
                and expectation_defined(cp.get('expected')) and
                cp.get('observables') and all(expectation_defined(v) for v in cp['observables'])):
            continue
        for oid in cp.get('obligationRefs', []):
            ob = obligations.get(oid)
            if ob and ob.get('requirementId') in requirements and ob.get('viewpoint') in viewpoints:
                refs.add(oid)
    return refs


def registered_sets(model, obligations):
    """Project explicit current links. Inventory completeness remains provisional."""
    from model_loader import approved_na
    expected = {ob['id'] for ob in obligations}
    applicable = {ob['id']: ob for ob in obligations if ob.get('applicability') == 'applicable'}
    reviewed_applicable = {oid for oid, ob in applicable.items()
        if model.reviews.get(oid, {}).get('decision') == 'approved'
        and ob.get('reviewId') in (None, model.reviews[oid].get('id'))}
    excluded = {ob['id'] for ob in obligations if ob.get('applicability') == 'NA'
                and ob.get('reason', '').strip() and approved_na(model, ob)}
    planned, approved = set(), set()
    for pattern in model.by_kind.get('VerificationPattern', []):
        if (model.profile not in pattern.get('profiles', [])
                or pattern.get('lifecycle') not in ('draft', 'reviewed', 'approved')):
            continue
        refs = planned_obligation_refs(pattern, applicable)
        planned.update(refs)
        review = model.reviews.get(pattern['id'], {})
        if pattern['lifecycle'] == 'approved' and review.get('decision') == 'approved':
            approved.update(refs & reviewed_applicable)
    return expected, planned, approved, excluded


def compact(sets, selected=None):
    """Union-based counts with bounded residual lists for the workbench."""
    e, p, a, x = sets
    if selected is not None:
        e = e & set(selected)
    result = compute(e, p & e, a & e, x & e, 'PROVISIONAL' if e else 'UNKNOWN')
    for field in ('unplanned', 'remaining', 'exclusionOverlap'):
        result[field + 'Count'] = len(result[field])
        result[field] = result[field][:50]
    return result
