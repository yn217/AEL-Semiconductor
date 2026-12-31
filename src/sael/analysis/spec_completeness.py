"""Spec completeness denominators (docs/83 7.1) and completion gate (7.2, 7.3).

Counts of different scopes are never merged. Missing evidence yields rate=None with a reason.
excludedCount is read as approved exclusions only (7.2: unapproved candidates stay in the denominator).
Also holds the coverage ledger rules of docs/verification-obligation-discovery-contract.md 5, 6, 8.
"""
import re
import json
from fractions import Fraction

from verification_plan import VIEWPOINT_ORDER

DIMENSIONS = ("source", "requirement", "condition", "operation", "interaction",
              "state/time", "configuration", "exception", "observation")
UNITS = {
    "source": ("chapter", "paragraph", "table_cell", "figure_caption", "footnote"),
    "requirement": ("leaf_requirement", "acceptance_criterion"),
    "condition": ("axis_partition", "case_output"),
    "operation": ("operation", "phase"),
    "interaction": ("relation", "resource", "transaction", "time_bounded_case"),
    "state/time": ("state_transition", "time_point", "delay_interval"),
    "configuration": ("profile", "legal_configuration"),
    "exception": ("reset", "error", "forbidden_stimulus"),
    "observation": ("checkpoint", "observation_checker"),
}
SCOPE_FIELDS = ("id", "snapshotId", "profileId", "catalogDigest", "partitionDigest",
                "ruleSetDigest", "bounds", "approvalState")
IDENTITY_FIELDS = SCOPE_FIELDS
COUNT_FIELDS = ("enumeratedCount", "evaluatedCount", "reviewedCount", "excludedCount",
                "unknownCount", "blockedCount", "failedCount")
_DECIMAL = re.compile(r"0|[1-9][0-9]*")


def _count(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def make_dimension(src):
    if not isinstance(src, dict) or "expectedCount" not in src or set(src) - {"expectedCount", *COUNT_FIELDS}:
        raise ValueError("dimension needs expectedCount and only known count fields")
    expected = src["expectedCount"]
    if expected is not None and not (isinstance(expected, str) and _DECIMAL.fullmatch(expected)):
        raise ValueError("expectedCount must be a decimal string or null")
    row = {"expectedCount": expected}
    for name in COUNT_FIELDS:
        row[name] = _count(src.get(name, 0), name)
    if expected is not None:
        applicable = int(expected) - row["excludedCount"]
        if applicable < 0:
            raise ValueError("excludedCount exceeds expectedCount")
        if row["enumeratedCount"] > int(expected):
            raise ValueError("enumeratedCount exceeds expectedCount")
        for name in ("evaluatedCount", "reviewedCount"):
            if row[name] > applicable:
                raise ValueError(f"{name} exceeds applicable targets")
        if sum(row[name] for name in ("evaluatedCount", "unknownCount", "blockedCount", "failedCount")) > applicable:
            raise ValueError("evaluation states exceed applicable targets")
    if ("evaluatedCount" in src and "reviewedCount" in src and
            row["reviewedCount"] > row["evaluatedCount"]):
        raise ValueError("reviewedCount exceeds evaluatedCount")
    if ("enumeratedCount" in src and "evaluatedCount" in src and
            row["evaluatedCount"] > row["enumeratedCount"]):
        raise ValueError("evaluatedCount exceeds enumeratedCount")
    return row


def dimension_from_targets(scope, expected_count, targets):
    """Count unique, scope-bound targets. Only approved exclusions reduce the denominator.

    Each target has key, scope, evaluationState, reviewState and exclusionState.
    Replayed identical records count once. Conflicting records must be resolved
    by the caller before counting.
    """
    make_scope(scope, {})
    if not isinstance(targets, (list, tuple)):
        raise ValueError("targets must be a list or tuple")
    identity = json.dumps({k: scope[k] for k in IDENTITY_FIELDS}, sort_keys=True, separators=(",", ":"))
    seen = {}
    counts = {name: 0 for name in COUNT_FIELDS}
    for target in targets:
        if not isinstance(target, dict) or set(target) != {
                "key", "scope", "evaluationState", "reviewState", "exclusionState"}:
            raise ValueError("target fields are invalid")
        key = target["key"]
        if not isinstance(key, str) or not key:
            raise ValueError("target key must be a non-empty string")
        make_scope(target["scope"], {})
        other = json.dumps({k: target["scope"][k] for k in IDENTITY_FIELDS}, sort_keys=True, separators=(",", ":"))
        if identity != other:
            raise ValueError("target belongs to a different scope")
        evaluation, review, exclusion = (target[k] for k in ("evaluationState", "reviewState", "exclusionState"))
        if evaluation not in ("queued", "evaluated", "unknown", "blocked", "failed"):
            raise ValueError("invalid evaluation state")
        if review not in ("pending", "reviewed") or exclusion not in ("none", "candidate", "approved"):
            raise ValueError("invalid review or exclusion state")
        if review == "reviewed" and evaluation != "evaluated":
            raise ValueError("reviewed target must be evaluated")
        if exclusion == "approved" and evaluation != "queued":
            raise ValueError("approved exclusion cannot also be an evaluation result")
        state = (evaluation, review, exclusion)
        if key in seen:
            if seen[key] != state:
                raise ValueError("conflicting records for target: " + key)
            continue
        seen[key] = state
        counts["enumeratedCount"] += 1
        counts["evaluatedCount"] += evaluation == "evaluated"
        counts["reviewedCount"] += review == "reviewed"
        counts["excludedCount"] += exclusion == "approved"
        for state_name in ("unknown", "blocked", "failed"):
            counts[state_name + "Count"] += evaluation == state_name
    return make_dimension(dict(expectedCount=expected_count, **counts))


def make_scope(scope, dimensions):
    """Build a validated CoverageScope. Absent dimensions are kept as unprovided, never zero-filled."""
    if not isinstance(scope, dict) or set(scope) != set(SCOPE_FIELDS):
        raise ValueError("scope must have exactly " + ",".join(SCOPE_FIELDS))
    for field in SCOPE_FIELDS:
        if field == "bounds":
            if not isinstance(scope[field], dict):
                raise ValueError("bounds must be an object")
        elif not isinstance(scope[field], str) or not scope[field]:
            raise ValueError(f"{field} must be a non-empty string")
    unknown = set(dimensions) - set(DIMENSIONS)
    if unknown:
        raise ValueError("unknown dimension: " + ", ".join(sorted(unknown)))
    return {**scope, "dimensions": {d: make_dimension(v) for d, v in dimensions.items()}}


def _rate(numerator, denominator, reason_if_none):
    if denominator is None:
        return {"numerator": numerator, "denominator": None, "rate": None, "reason": reason_if_none}
    if denominator == 0:
        return {"numerator": numerator, "denominator": 0, "rate": None, "reason": "denominator is zero"}
    return {"numerator": numerator, "denominator": denominator,
            "rate": float(Fraction(numerator, denominator)), "reason": None}


def rates(scope, dimension):
    """Enumeration / evaluation / review rates. unknown, blocked and failed never count as evaluated."""
    row = scope["dimensions"].get(dimension)
    if row is None:
        reason = "dimension not provided"
        return {k: _rate(0, None, reason) for k in ("enumeration", "evaluation", "review")} | {
            "denominatorApproved": False}
    expected = None if row["expectedCount"] is None else int(row["expectedCount"])
    applicable = None if expected is None else expected - row["excludedCount"]
    reason = "expectedCount is unknown"
    return {"enumeration": _rate(row["enumeratedCount"], expected, reason),
            "evaluation": _rate(row["evaluatedCount"], applicable, reason),
            "review": _rate(row["reviewedCount"], applicable, reason),
            "denominatorApproved": scope["approvalState"] == "approved"}


def combine_scopes(scopes, dimension):
    """Sum a dimension's counts only across entries of one identical scope identity."""
    if dimension not in DIMENSIONS:
        raise ValueError("unknown dimension")
    if not scopes:
        raise ValueError("no scopes")
    first = scopes[0]
    for other in scopes[1:]:
        if any(other[f] != first[f] for f in IDENTITY_FIELDS):
            raise ValueError("refusing to combine counts from different scopes")
    rows = [s["dimensions"].get(dimension) for s in scopes]
    if any(r is None or r["expectedCount"] is None for r in rows):
        raise ValueError("cannot combine unknown or unprovided denominators")
    total = {k: sum(r[k] for r in rows) for k in COUNT_FIELDS}
    total["expectedCount"] = str(sum(int(r["expectedCount"]) for r in rows))
    return total

# Specification-completeness rates and completion gate (docs/83 section 7.2).

# Separate from the verification coverage of docs/24 (plan/link/run/PASS/measured coverage): nothing here reads those.
#  - Denominator: expectedCount minus approved exclusions. Unapproved exclusion candidates stay in the denominator.
#  - enumeration = enumerated / planned, evaluation = evaluated / applicable, review = reviewed / applicable.
#  - null or zero denominator, or any missing count that is needed, gives rate=None plus a reason (never a guessed value).
#  - unknown / blocked / failed are never counted as evaluated.
#  - The gate never claims that unknown requirements are absent.
# 
SCOPE_KEYS = ('id', 'snapshotId', 'profileId', 'catalogDigest', 'partitionDigest', 'ruleSetDigest', 'bounds')
COUNT_KEYS = ('expectedCount', 'enumeratedCount', 'evaluatedCount', 'reviewedCount', 'excludedCount',
              'excludedApprovedCount', 'unknownCount', 'blockedCount', 'failedCount')
NOTE = 'Completion does not prove the absence of unknown requirements.'


def _dec_count(value, name):
    if value is None:
        return None
    if not isinstance(value, str) or not _DECIMAL.fullmatch(value):
        raise ValueError(name + ' must be a canonical decimal string or null')
    return int(value)


def _ratio(numerator, denominator, why_missing):
    if numerator is None or denominator is None:
        return dict(rate=None, reason=why_missing)
    if denominator == 0:
        return dict(rate=None, reason='denominator is zero')
    return dict(rate=float(Fraction(numerator, denominator)), numerator=str(numerator),
                denominator=str(denominator), reason=None)


class CountConsistencyError(ValueError):
    """Counts cannot describe the same target set."""


def gate_dimension_rates(dim):
    if not isinstance(dim, dict):
        raise ValueError('dimension must be an object')
    c = {k: _dec_count(dim.get(k), k) for k in COUNT_KEYS}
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
    if evaluated is not None:
        if c['enumeratedCount'] is not None and evaluated > c['enumeratedCount']:
            raise CountConsistencyError('evaluatedCount exceeds enumeratedCount')
        if c['reviewedCount'] is not None and c['reviewedCount'] > evaluated:
            raise CountConsistencyError('reviewedCount exceeds evaluatedCount')
    if applicable is not None:
        for k in ('enumeratedCount', 'evaluatedCount', 'reviewedCount'):
            ceiling = expected if k == 'enumeratedCount' else applicable
            if c[k] is not None and c[k] > ceiling:
                raise ValueError(k + ' exceeds the applicable targets')
        open_ = [c[k] for k in ('unknownCount', 'blockedCount', 'failedCount')]
        if evaluated is not None and sum(v or 0 for v in open_) + evaluated > applicable:
            raise ValueError('evaluated + unknown + blocked + failed exceeds the applicable targets')
    return dict(
        applicable=None if applicable is None else str(applicable),
        enumeration=_ratio(c['enumeratedCount'], expected, 'planned count is unknown'),
        evaluation=_ratio(evaluated, applicable, 'applicable count or evaluated count is unknown'),
        review=_ratio(c['reviewedCount'], applicable, 'applicable count or reviewed count is unknown'),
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
        elif c[k] != (int(r['counts']['expectedCount']) if k == 'enumeratedCount' else app):
            out.append(name + ': ' + label)
    for k in ('unknownCount', 'blockedCount', 'failedCount'):
        if c[k] is None:
            out.append(name + ': ' + k + ' unknown')
        elif c[k]:
            out.append(name + ': ' + k + ' is ' + str(c[k]))
    if r['unapprovedExclusions'] is None:
        out.append(name + ': exclusion decisions unknown')
    elif r['unapprovedExclusions'] != '0':
        out.append(name + ': unapproved exclusion candidates remain')
    return out


def evaluate(scope, dimensions, gate):
    """gate: {scopeFixed, cursorExhausted: bool|None, missingMaterials, undecidedApplicability: int|None}."""
    if not isinstance(scope, dict) or any(scope.get(k) is None for k in SCOPE_KEYS):
        raise ValueError('scope needs ' + ', '.join(SCOPE_KEYS))
    if (not isinstance(scope['bounds'], dict) or any(not isinstance(scope[k], str) or not scope[k].strip()
            for k in SCOPE_KEYS if k != 'bounds')):
        raise ValueError('scope identity must contain nonempty strings and object bounds')
    if not isinstance(dimensions, dict) or not dimensions or any(d not in DIMENSIONS for d in dimensions):
        raise ValueError('dimensions must be a non-empty object keyed by known dimension names')
    if not isinstance(gate, dict):
        raise ValueError('gate must be an object')
    blockers, unknown = [], []
    rates = {}
    for name, dim in dimensions.items():
        try:
            rates[name] = gate_dimension_rates(dim)
        except CountConsistencyError as error:
            blockers.append(name + ': ' + str(error))
            unavailable = dict(rate=None, reason='inconsistent counts')
            rates[name] = dict(applicable=None, enumeration=unavailable, evaluation=unavailable,
                               review=unavailable, unapprovedExclusions=None, counts={})
    if scope.get('approvalState') is None:
        unknown.append('scope approvalState')
    elif scope['approvalState'] != 'approved':
        blockers.append('scope is not approved')
    required = scope['bounds'].get('dimensions')
    if required is not None:
        if (not isinstance(required, list) or not required or any(not isinstance(d, str) or d not in DIMENSIONS for d in required)
                or len(set(required)) != len(required)):
            raise ValueError('scope dimensions must be distinct known dimension names')
        for name in sorted(set(required) - set(dimensions)):
            unknown.append(name + ': dimension not provided')
        if set(dimensions) - set(required):
            raise ValueError('dimensions outside frozen scope')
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
    identity = {k: scope[k] for k in SCOPE_KEYS}
    identity['approvalState'] = scope.get('approvalState')
    return json.dumps(identity, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def reevaluate(history, scope, dimensions, gate):
    """Evaluate a changed scope; earlier evaluations keep their own denominators and are marked superseded."""
    if any(scope_key(h['scope']) == scope_key(scope) for h in history):
        raise ValueError('scope unchanged: re-evaluation requires a changed scope')
    new = evaluate(scope, dimensions, gate)
    return [dict(h, superseded=True) for h in history] + [dict(new, superseded=False)]


def combine_evaluations(evaluations, dimension, kind):
    """Sum numerators across evaluations; refused when they come from different scopes."""
    if len({scope_key(e['scope']) for e in evaluations}) > 1:
        raise ValueError('Counts of different scopes must not be combined')
    return sum(int(e['dimensions'][dimension][kind]['numerator']) for e in evaluations
               if e['dimensions'][dimension][kind]['rate'] is not None)


def combine(items, dimension, kind=None):
    """kind=None: sum scope counts (combine_scopes); otherwise sum evaluation numerators (combine_evaluations)."""
    if kind is None:
        return combine_scopes(items, dimension)
    return combine_evaluations(items, dimension, kind)


# Coverage ledger rules: pure functions over caller-supplied counts. Unknown inputs return None with a reason.
COUNTS = ('enumeratedCount', 'evaluatedCount', 'reviewedCount', 'excludedCount',
          'unknownCount', 'blockedCount', 'failedCount')
KEY_FIELDS = ('requirementId', 'acceptanceId', 'profileId', 'viewpointId', 'partitionId',
              'caseId', 'expectationId', 'ruleVersion')
NULLABLE_KEY_FIELDS = ('caseId', 'expectationId')


class LedgerError(ValueError):
    pass


def _ledger_count(value, name):
    if value is None:
        return None
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or (len(value) > 1 and value[0] == '0'):
        raise LedgerError(f'{name} must be a canonical decimal string or null')
    return int(value)


def _counts(dim):
    return {name: _ledger_count(dim.get(name, '0'), name) for name in COUNTS}


def dimension_rates(dim):
    """Rates for one dimension.

    With an explicit excludedApprovedCount the gate form is used (rate is a float, unapproved exclusions
    stay in the denominator). Without it excludedCount is read as approved exclusions and each rate is
    {'rate': (num, den) | None, 'reason': str | None}.
    """
    if isinstance(dim, dict) and 'excludedApprovedCount' in dim:
        return gate_dimension_rates(dim)
    return ledger_dimension_rates(dim)


def ledger_dimension_rates(dim):
    expected = _ledger_count(dim.get('expectedCount'), 'expectedCount')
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
    identities = {json.dumps({k: s.get(k) for k in IDENTITY_FIELDS}, sort_keys=True,
                             separators=(',', ':'), ensure_ascii=False) for s in scopes}
    if len(identities) > 1:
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
        applicable = ledger_dimension_rates(dim)['applicable']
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
