"""Coverage ledger rules for docs/83 v0.20 7.1-7.3 and docs/verification-obligation-discovery-contract.md 5, 6, 8.

Pure functions over caller-supplied counts. Unknown inputs return None with a reason; nothing here
approves, evaluates or runs a target, and results are meaningful only inside one fixed scope.
"""
from verification_plan import VIEWPOINT_ORDER

COUNTS = ('enumeratedCount', 'evaluatedCount', 'reviewedCount', 'excludedCount',
          'unknownCount', 'blockedCount', 'failedCount')
KEY_FIELDS = ('requirementId', 'acceptanceId', 'profileId', 'viewpointId', 'partitionId',
              'caseId', 'expectationId', 'ruleVersion')
NULLABLE_KEY_FIELDS = ('caseId', 'expectationId')


class LedgerError(ValueError):
    pass


def _count(value, name):
    if value is None:
        return None
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or (len(value) > 1 and value[0] == '0'):
        raise LedgerError(f'{name} must be a canonical decimal string or null')
    return int(value)


def _counts(dim):
    return {name: _count(dim.get(name, '0'), name) for name in COUNTS}


def dimension_rates(dim):
    """Rates for one dimension; each is {'rate': (num, den) | None, 'reason': str | None}."""
    expected = _count(dim.get('expectedCount'), 'expectedCount')
    c = _counts(dim)
    if expected is None:
        unknown = dict(rate=None, reason='denominator_unknown')
        return dict(enumeration=unknown, evaluation=unknown, review=unknown,
                    applicable=None, undecided=c['unknownCount'])
    if c['excludedCount'] > expected:
        raise LedgerError('excludedCount exceeds expectedCount')
    applicable = expected - c['excludedCount']
    out = {}
    for key, num, den in (('enumeration', c['enumeratedCount'], expected),
                          ('evaluation', c['evaluatedCount'], applicable),
                          ('review', c['reviewedCount'], applicable)):
        out[key] = dict(rate=(num, den), reason=None) if den else dict(rate=None, reason='zero_denominator')
    return dict(out, applicable=applicable, undecided=c['unknownCount'])


def merge_scopes(scopes):
    """Counts of different scopes must never be summed."""
    if len({s.get('id') for s in scopes}) > 1:
        raise LedgerError('counts from different scopes must not be merged')
    return scopes[0] if scopes else None


def completion(scope, *, cursor_consumed, unavailable_artifacts=0):
    """Fixed-scope completion gate; returns (complete, reasons). Not a proof that no requirement is missing."""
    reasons = []
    if scope.get('approvalState') != 'approved':
        reasons.append('scope_not_fixed')
    if not cursor_consumed:
        reasons.append('cursor_not_consumed')
    if unavailable_artifacts:
        reasons.append('source_material_missing')
    dims = scope.get('dimensions', {})
    if not dims:
        reasons.append('no_dimensions')
    for name, dim in sorted(dims.items()):
        applicable = dimension_rates(dim)['applicable']
        if applicable is None:
            reasons.append(f'{name}:denominator_unknown')
            continue
        c = _counts(dim)
        if c['unknownCount']:
            reasons.append(f'{name}:undecided')
        if c['blockedCount'] or c['failedCount']:
            reasons.append(f'{name}:blocked_or_failed')
        if c['evaluatedCount'] < applicable:
            reasons.append(f'{name}:not_evaluated')
        if c['reviewedCount'] < applicable:
            reasons.append(f'{name}:not_reviewed')
    return not reasons, reasons


def viewpoint_denominator(leaf_acceptance_count, profile_count=1):
    return leaf_acceptance_count * profile_count * len(VIEWPOINT_ORDER)


def target_key(**fields):
    """Canonical TargetKey tuple; model names or attempt numbers are rejected as extra fields."""
    extra = set(fields) - set(KEY_FIELDS)
    if extra:
        raise LedgerError(f'unexpected key fields: {sorted(extra)}')
    for name in KEY_FIELDS:
        if name not in fields:
            raise LedgerError(f'missing key field: {name}')
        if fields[name] is None and name not in NULLABLE_KEY_FIELDS:
            raise LedgerError(f'{name} must not be null')
    if fields['viewpointId'] not in VIEWPOINT_ORDER:
        raise LedgerError('unknown viewpointId')
    return tuple(fields[n] for n in KEY_FIELDS)


def generation_status(target_keys, candidates, approved_keys=()):
    """Unprocessed = known keys without a candidate. Extra candidates never reduce it; approval is separate."""
    known = set(target_keys)
    covered = {c for c in candidates if c in known}
    approved = {k for k in approved_keys if k in covered}
    return dict(total=len(known), candidateCovered=len(covered), unprocessed=len(known) - len(covered),
                planSatisfied=len(approved), extraCandidates=len(set(candidates) - known))
