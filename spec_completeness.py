"""Specification-completeness rates and completion gate (docs/83 section 7.2).

Separate from the verification coverage of docs/24 (plan/link/run/PASS/measured coverage): nothing here reads those.
 - Denominator: expectedCount minus approved exclusions. Unapproved exclusion candidates stay in the denominator.
 - enumeration = enumerated / planned, evaluation = evaluated / applicable, review = reviewed / applicable.
 - null or zero denominator, or any missing count that is needed, gives rate=None plus a reason (never a guessed value).
 - unknown / blocked / failed are never counted as evaluated.
 - The gate never claims that unknown requirements are absent.
Counts are decimal strings (or None = unknown). Pure functions.
"""
from fractions import Fraction

DIMENSIONS = ('source', 'requirement', 'condition', 'operation', 'interaction',
              'state/time', 'configuration', 'exception', 'observation')
SCOPE_KEYS = ('id', 'snapshotId', 'profileId', 'catalogDigest', 'partitionDigest', 'ruleSetDigest', 'bounds')
COUNT_KEYS = ('expectedCount', 'enumeratedCount', 'evaluatedCount', 'reviewedCount', 'excludedCount',
              'excludedApprovedCount', 'unknownCount', 'blockedCount', 'failedCount')
NOTE = 'Completion does not prove the absence of unknown requirements.'


def _count(value, name):
    if value is None:
        return None
    if not isinstance(value, str) or not value.isascii() or not value.isdigit():
        raise ValueError(name + ' must be a decimal string or null')
    return int(value)


def _rate(numerator, denominator, why_missing):
    if numerator is None or denominator is None:
        return dict(rate=None, reason=why_missing)
    if denominator == 0:
        return dict(rate=None, reason='denominator is zero')
    return dict(rate=float(Fraction(numerator, denominator)), numerator=str(numerator),
                denominator=str(denominator), reason=None)


def dimension_rates(dim):
    if not isinstance(dim, dict):
        raise ValueError('dimension must be an object')
    c = {k: _count(dim.get(k), k) for k in COUNT_KEYS}
    expected, excluded, approved = c['expectedCount'], c['excludedCount'], c['excludedApprovedCount']
    if approved is None and excluded == 0:
        approved = 0
    if excluded is not None and approved is not None and approved > excluded:
        raise ValueError('approved exclusions exceed exclusion candidates')
    applicable = None
    if expected is not None and approved is not None:
        if approved > expected:
            raise ValueError('approved exclusions exceed expectedCount')
        applicable = expected - approved
    evaluated = c['evaluatedCount']
    if applicable is not None:
        for k in ('enumeratedCount', 'evaluatedCount', 'reviewedCount'):
            if c[k] is not None and c[k] > applicable:
                raise ValueError(k + ' exceeds the applicable targets')
        open_ = [c[k] for k in ('unknownCount', 'blockedCount', 'failedCount')]
        if evaluated is not None and sum(v or 0 for v in open_) + evaluated > applicable:
            raise ValueError('evaluated + unknown + blocked + failed exceeds the applicable targets')
    return dict(
        applicable=None if applicable is None else str(applicable),
        enumeration=_rate(c['enumeratedCount'], applicable, 'planned count or approved exclusion is unknown'),
        evaluation=_rate(evaluated, applicable, 'applicable count or evaluated count is unknown'),
        review=_rate(c['reviewedCount'], applicable, 'applicable count or reviewed count is unknown'),
        unapprovedExclusions=None if excluded is None or approved is None else str(excluded - approved),
        counts=c)


def _blockers(name, r):
    if r['applicable'] is None:
        return [name + ': applicable count unknown']
    app = int(r['applicable'])
    if app == 0:
        return [name + ': no applicable targets']
    out, c = [], r['counts']
    for k, label in (('enumeratedCount', 'not fully enumerated'), ('evaluatedCount', 'not fully evaluated'),
                     ('reviewedCount', 'not fully reviewed')):
        if c[k] is None:
            out.append(name + ': ' + k + ' unknown')
        elif c[k] != app:
            out.append(name + ': ' + label)
    for k in ('unknownCount', 'blockedCount', 'failedCount'):
        if c[k] is None:
            out.append(name + ': ' + k + ' unknown')
        elif c[k]:
            out.append(name + ': ' + k + ' is ' + str(c[k]))
    if r['unapprovedExclusions'] not in (None, '0'):
        out.append(name + ': unapproved exclusion candidates remain')
    return out


def evaluate(scope, dimensions, gate):
    """gate: {scopeFixed, cursorExhausted: bool|None, missingMaterials, undecidedApplicability: int|None}."""
    if not isinstance(scope, dict) or any(scope.get(k) is None for k in SCOPE_KEYS):
        raise ValueError('scope needs ' + ', '.join(SCOPE_KEYS))
    if not isinstance(dimensions, dict) or not dimensions or any(d not in DIMENSIONS for d in dimensions):
        raise ValueError('dimensions must be a non-empty object keyed by known dimension names')
    if not isinstance(gate, dict):
        raise ValueError('gate must be an object')
    rates = {n: dimension_rates(d) for n, d in dimensions.items()}
    blockers, unknown = [], []
    for key in ('scopeFixed', 'cursorExhausted'):
        v = gate.get(key)
        if v is None:
            unknown.append(key)
        elif type(v) is not bool:
            raise ValueError(key + ' must be bool or null')
        elif not v:
            blockers.append(key + ' is false')
    for key in ('missingMaterials', 'undecidedApplicability'):
        v = gate.get(key)
        if v is None:
            unknown.append(key)
        elif type(v) is not int or v < 0:
            raise ValueError(key + ' must be a non-negative integer or null')
        elif v:
            blockers.append(key + ' is ' + str(v))
    for n, r in rates.items():
        blockers += _blockers(n, r)
    status = 'incomplete' if blockers else 'unknown' if unknown else 'complete'
    return dict(scope=dict(scope), dimensions=rates, status=status, complete=status == 'complete',
                blockers=blockers, unknown=unknown, note=NOTE)


def scope_key(scope):
    return repr({k: scope[k] for k in SCOPE_KEYS})


def reevaluate(history, scope, dimensions, gate):
    """Evaluate a changed scope; earlier evaluations keep their own denominators and are marked superseded."""
    if any(scope_key(h['scope']) == scope_key(scope) for h in history):
        raise ValueError('scope unchanged: re-evaluation requires a changed scope')
    new = evaluate(scope, dimensions, gate)
    return [dict(h, superseded=True) for h in history] + [dict(new, superseded=False)]


def combine(evaluations, dimension, kind):
    """Sum numerators across evaluations; refused when they come from different scopes."""
    if len({scope_key(e['scope']) for e in evaluations}) > 1:
        raise ValueError('Counts of different scopes must not be combined')
    return sum(int(e['dimensions'][dimension][kind]['numerator']) for e in evaluations
               if e['dimensions'][dimension][kind]['rate'] is not None)
