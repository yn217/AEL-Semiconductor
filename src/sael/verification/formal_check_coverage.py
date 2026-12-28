"""SEC-023 section 15: independent coverage tallies for formal check obligations.

Rates are ratios over the expected obligation set; an unknown or empty denominator gives None.
Decided (sat+unsat) is not a proof rate, and bounded results are never counted as unbounded proofs.
"""

STATUS_FIELDS = ('sat', 'unsat', 'unknown', 'timeout', 'error', 'canceled')


def _rate(numerator, denominator):
    if not denominator:
        return None
    return numerator / denominator


def model_coverage(obligations, recorded, model_approved):
    """Coverage of one registered model, using its obligation ordinals only.

    Result review and project-wide expected obligations are not provided by the
    local ledger. Neither can be inferred from model approval or SAT/UNSAT.
    """
    expected = {o["id"] for o in obligations}
    latest, unexpected = {}, set()
    for ordinal, status in recorded:
        if type(ordinal) is not int or not 0 <= ordinal < len(obligations):
            unexpected.add(ordinal)
            continue
        latest[obligations[ordinal]["id"]] = status if isinstance(status, str) and status else "UNKNOWN"
    statuses = {}
    for status in latest.values():
        statuses[status] = statuses.get(status, 0) + 1
    decided = sum(s in ("SAT", "UNSAT") for s in latest.values())
    bounded = len({o["id"] for o in obligations if o.get("mode") == "BMC"
                   and latest.get(o["id"]) in ("SAT", "UNSAT")})
    return dict(scope="registered_model", expected=len(expected), recorded=len(latest),
                notRecorded=len(expected - latest.keys()), decided=decided,
                undecided=len(expected) - decided, statuses=statuses, boundedDecided=bounded,
                recordedRate=_rate(len(latest), len(expected)),
                decidedRate=_rate(decided, len(expected)), modelApproved=bool(model_approved),
                resultApproval="NOT_REVIEWED", approvedRate=None, approvedExclusions=None,
                projectExpected=None, unexpectedOrdinals=sorted(unexpected, key=str))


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
