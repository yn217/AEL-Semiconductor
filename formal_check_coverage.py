"""SEC-023 section 15: independent coverage tallies for formal check obligations.

Rates are ratios over the expected obligation set; an unknown or empty denominator gives None.
Decided (sat+unsat) is not a proof rate, and bounded results are never counted as unbounded proofs.
"""

STATUS_FIELDS = ('sat', 'unsat', 'unknown', 'timeout', 'error', 'canceled')


def _rate(numerator, denominator):
    if not denominator:
        return None
    return numerator / denominator


def summarize(expected, results):
    """expected: iterable of obligation ids, or None when the denominator is unknown.
    results: dicts with obligationId, status, scope, and optional modelReview, assumptionReview,
    witnessRechecked, reviewState. Duplicate results for one obligation keep the last one."""
    expected_ids = None if expected is None else set(expected)
    latest = {}
    for result in results:
        latest[result['obligationId']] = result
    unexpected = sorted(i for i in latest if expected_ids is not None and i not in expected_ids)
    counted = [r for i, r in latest.items() if expected_ids is None or i in expected_ids]
    executed = [r for r in counted if r.get('status') != 'not_run']
    tally = {name: sum(1 for r in executed if r['status'] == name) for name in STATUS_FIELDS}
    total = None if expected_ids is None else len(expected_ids)
    decided = tally['sat'] + tally['unsat']
    return dict(
        expected=total,
        executed=len(executed),
        notRun=None if total is None else total - len(executed),
        **tally,
        modelApproved=sum(1 for r in counted if r.get('modelReview') == 'approved'),
        assumptionApproved=sum(1 for r in counted if r.get('assumptionReview') == 'approved'),
        witnessRechecked=sum(1 for r in counted if r.get('witnessRechecked') is True),
        reviewApproved=sum(1 for r in counted if r.get('reviewState') == 'approved'),
        boundedDecided=sum(1 for r in executed if r['status'] in ('sat', 'unsat') and r.get('scope') != 'unbounded'),
        unexpectedObligations=unexpected,
        executionRate=_rate(len(executed), total),
        decidedRate=_rate(decided, total),
        provedRate=None,
    )
