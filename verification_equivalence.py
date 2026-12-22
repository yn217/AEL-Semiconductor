"""Classify a pair of verification patterns (docs/82 7.2). Conservative: missing evidence gives unknown."""
import hashlib
import json

CLASSES = ('exact', 'equivalence_candidate', 'left_included', 'right_included',
           'partial_overlap', 'distinct', 'unknown')
_SIGNATURE_KEYS = ('profileId', 'scopeRef', 'preconditionRefs', 'stimulusSequence', 'temporalRelations',
                   'resourceRelations', 'expectedChecks', 'obligationRefs', 'semanticVersion',
                   'reachabilityAssumptionRefs')
# Lists whose order is meaningful must never be sorted; the rest are sets.
_UNORDERED = ('preconditionRefs', 'obligationRefs', 'reachabilityAssumptionRefs', 'resourceRelations')


def _canon(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def _normal(signature):
    result = {}
    for key in _SIGNATURE_KEYS:
        value = signature.get(key)
        if key in _UNORDERED and isinstance(value, list):
            value = sorted(value, key=_canon)
        if key == 'expectedChecks' and isinstance(value, list):
            value = sorted((_without_id(c) for c in value), key=_canon)
        result[key] = value
    return result


def _without_id(check):
    return {k: v for k, v in check.items() if k != 'id'}


def signature_hash(signature):
    return hashlib.sha256(_canon(_normal(signature)).encode('utf-8')).hexdigest()


def _check_key(check):
    return _canon([check.get('observationRef'), check.get('time')])


def _pair_checks(left, right):
    matched, rest_left, rest_right = [], list(left), list(right)
    for a in left:
        for b in rest_right:
            if _canon(_without_id(a)) == _canon(_without_id(b)):
                matched.append([a.get('id'), b.get('id')])
                rest_left.remove(a)
                rest_right.remove(b)
                break
    return matched, rest_left, rest_right


def _usable(result, snapshot_id, profile_id):
    """Return (status, reason). Only decided results of the same snapshot/profile count."""
    if not isinstance(result, dict):
        return None, 'solver result missing'
    for key, expected in (('snapshotId', snapshot_id), ('profileId', profile_id)):
        if result.get(key) is not None and expected is not None and result[key] != expected:
            return None, 'solver result %s differs' % key
    if result.get('assumptionStatus') in ('inconsistent', 'unknown'):
        return None, 'assumptions %s' % result['assumptionStatus']
    if result.get('status') not in ('sat', 'unsat'):
        return None, 'solver status %s' % result.get('status')
    return result['status'], None


def classify(left, right, solver_results=None, snapshot_id=None):
    """left/right: PatternSignature plus 'id'. solver_results: {'leftInRight': SolverResult of P and not Q,
    'rightInLeft': SolverResult of Q and not P}; unsat means that direction holds on the condition domain."""
    solver_results = solver_results or {}
    refs = [r['taskId'] for r in solver_results.values() if isinstance(r, dict) and r.get('taskId')]
    scope = _canon([left.get('scopeRef'), right.get('scopeRef')])
    out = dict(leftId=left.get('id'), rightId=right.get('id'), scopeDigest=hashlib.sha256(scope.encode()).hexdigest(),
               matchedCheckpointPairs=[], unmatchedLeft=[], unmatchedRight=[], solverResultRefs=refs,
               direction=None)

    def done(classification, rationale, **extra):
        return dict(out, classification=classification, rationale=rationale, **extra)

    a, b = _normal(left), _normal(right)
    if _canon(a) == _canon(b):
        matched, _, _ = _pair_checks(left.get('expectedChecks') or [], right.get('expectedChecks') or [])
        return done('exact', 'normalized signatures are identical', matchedCheckpointPairs=matched)
    for key, text in (('profileId', 'profile'), ('scopeRef', 'scope'), ('semanticVersion', 'semantic version'),
                      ('reachabilityAssumptionRefs', 'reachability assumptions')):
        if a[key] != b[key]:
            return done('unknown', '%s differs; not compared' % text)
    for key in ('stimulusSequence', 'temporalRelations', 'resourceRelations'):
        if a[key] != b[key]:
            return done('distinct', '%s differs (order-sensitive comparison)' % key)

    matched, ul, ur = _pair_checks(left.get('expectedChecks') or [], right.get('expectedChecks') or [])
    out.update(matchedCheckpointPairs=matched, unmatchedLeft=[c.get('id') for c in ul],
               unmatchedRight=[c.get('id') for c in ur])
    if ul or ur:
        if {_check_key(c) for c in ul} & {_check_key(c) for c in ur}:
            return done('unknown', 'same observation and time carry different expectations')
        if {c.get('observationRef') for c in ul} & {c.get('observationRef') for c in ur}:
            return done('unknown', 'same observation point is checked at different times')
        if matched:
            return done('partial_overlap', 'same stimulus; expectations or observations are missing on one side')
        return done('distinct', 'same stimulus but no expectation is shared')
    if a['obligationRefs'] != b['obligationRefs']:
        return done('partial_overlap', 'same stimulus and checks; obligations differ')

    if a['preconditionRefs'] == b['preconditionRefs']:
        return done('equivalence_candidate', 'same stimulus, checks and preconditions; needs independent review')
    results = {}
    for name in ('leftInRight', 'rightInLeft'):
        status, reason = _usable(solver_results.get(name), snapshot_id, left.get('profileId'))
        if status is None:
            return done('unknown', 'condition difference undecided: %s (%s)' % (reason, name))
        results[name] = status
    lir, ril = results['leftInRight'] == 'unsat', results['rightInLeft'] == 'unsat'
    if lir and ril:
        return done('equivalence_candidate', 'condition difference unsat both ways; needs independent review',
                    direction='both')
    if lir:
        return done('left_included', 'left conditions are included in right; needs independent review',
                    direction='left_in_right')
    if ril:
        return done('right_included', 'right conditions are included in left; needs independent review',
                    direction='right_in_left')
    return done('unknown', 'conditions are incomparable in both directions')
