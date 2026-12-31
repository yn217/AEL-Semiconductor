"""Side-by-side comparison of two independent interpretation lanes (EXT-139 candidate).

Pure and deterministic: no majority vote, no approval, no writes. Agreement is only
ever a candidate; unprocessed targets are never filled from the other lane.
"""

from collections import Counter
import json

REQUIRED = ('id', 'targetKey', 'attemptRef', 'scopeDigest', 'classification', 'observableRefs', 'phase')
CLASSES = {'defined_direct', 'defined_derived', 'missing_candidate', 'conflict_candidate',
           'ambiguous', 'incomplete_search', 'not_applicable_candidate'}
NEEDS_ANCHOR = {'defined_direct', 'defined_derived', 'conflict_candidate'}


def validate_record(record, scope_digest):
    """Return a list of problems; an empty list means the record is valid."""
    if not isinstance(record, dict):
        return ['record_not_object']
    problems = [f'missing:{f}' for f in REQUIRED if record.get(f) in (None, '', [])]
    for field in ('id', 'targetKey', 'attemptRef', 'scopeDigest', 'classification', 'phase'):
        if not isinstance(record.get(field), str) or not record[field].strip():
            problems.append('invalid:' + field)
    for field in ('observableRefs', 'expected', 'sourceAnchorRefs', 'assumptionRefs'):
        value = record.get(field, [])
        if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
            problems.append('invalid:' + field)
    if record.get('conditionRef') is not None and not isinstance(record['conditionRef'], str):
        problems.append('invalid:conditionRef')
    if not isinstance(record.get('classification'), str) or record['classification'] not in CLASSES:
        problems.append('bad_classification')
    if isinstance(record.get('classification'), str) and record['classification'] in NEEDS_ANCHOR and not record.get('sourceAnchorRefs'):
        problems.append('missing:sourceAnchorRefs')
    if record.get('classification') in ('defined_direct', 'defined_derived') and not record.get('expected'):
        problems.append('missing:expected')
    if record.get('scopeDigest') != scope_digest:
        problems.append('stale_scope')
    return problems


def _lane(records, scope_digest):
    valid, rejected = {}, []
    counts = Counter(r['id'] for r in records if isinstance(r, dict) and isinstance(r.get('id'), str))
    for r in records:
        problems = validate_record(r, scope_digest)
        r = r if isinstance(r, dict) else {}
        if isinstance(r.get('id'), str) and counts[r['id']] > 1:
            problems.append('duplicate_record_id')
        if problems:
            rejected.append({'id': r.get('id'), 'targetKey': r.get('targetKey'), 'problems': problems})
        else:
            valid.setdefault(r['targetKey'], []).append(r)
    return valid, rejected


def _expect(rs):
    return frozenset(e for r in rs for e in r.get('expected', ()))


def _assumptions(rs):
    return {tuple(r.get('assumptionRefs') or ()) for r in rs}


def _bindings(rs):
    # Preserve which expectation belongs to which condition and observable.
    return {(frozenset(r['observableRefs']), r['phase'], r.get('conditionRef'),
             frozenset(r.get('expected') or ()), frozenset(r.get('assumptionRefs') or ()),
             r['classification']) for r in rs}


def _axis_differences(left, right):
    axes = ('observableRefs', 'phase', 'conditionRef', 'expected', 'assumptionRefs', 'classification')
    def values(records, field):
        return {v for r in records for v in (r.get(field) if isinstance(r.get(field), list)
                                            else [r.get(field)])}
    return [dict(axis=field, left=sorted(values(left, field), key=repr),
                 right=sorted(values(right, field), key=repr)) for field in axes
            if values(left, field) != values(right, field)]


def _evidence_bindings(records):
    grouped = {}
    for r in records:
        key = json.dumps([sorted(r['observableRefs']), r['phase'], r.get('conditionRef'),
                          sorted(r.get('expected') or []), sorted(r.get('assumptionRefs') or []),
                          r['classification']], separators=(',', ':'))
        grouped.setdefault(key, set()).update(r.get('sourceAnchorRefs') or [])
    return grouped


def _relation(left, right):
    lo = {o for r in left for o in r['observableRefs']}
    ro = {o for r in right for o in r['observableRefs']}
    if lo != ro:
        return 'observable_difference', 'observableRefs'
    if {r['phase'] for r in left} != {r['phase'] for r in right}:
        return 'time_difference', 'phase'
    lc, rc = {r['classification'] for r in left}, {r['classification'] for r in right}
    if (lc | rc) & {'incomplete_search', 'ambiguous'}:
        return 'incomplete', 'classification'
    if lc == rc == {'not_applicable_candidate'}:
        return 'not_applicable_candidate', None
    if lc == rc == {'missing_candidate'}:
        return 'both_missing', None
    if ('not_applicable_candidate' in lc) != ('not_applicable_candidate' in rc):
        return 'applicability_difference', 'classification'
    if {r.get('conditionRef') for r in left} != {r.get('conditionRef') for r in right}:
        return 'condition_difference', 'conditionRef'
    if _expect(left) != _expect(right):
        return 'expectation_difference', 'expected'
    if _assumptions(left) != _assumptions(right):
        return 'assumption_difference', 'assumptionRefs'
    if lc != rc:
        return 'finding_difference', 'classification'
    if _bindings(left) != _bindings(right):
        return 'finding_difference', 'record_bindings'
    return 'agreement_candidate', None


def compare_lanes(plan, left_records, right_records, *, independence_verified=False):
    """plan: {'scopeDigest', 'targetKeys'}. Returns diffs, matrix, union and queues."""
    scope = plan['scopeDigest']
    left, left_bad = _lane(left_records, scope)
    right, right_bad = _lane(right_records, scope)
    targets = list(plan['targetKeys'])
    diffs, matrix, unprocessed = [], {}, []
    for key in targets:
        l, r = left.get(key, []), right.get(key, [])
        matrix[key] = {'left': 'processed' if l else 'unprocessed', 'right': 'processed' if r else 'unprocessed'}
        if not l and not r:
            unprocessed.append(key)
            continue
        if not l or not r:
            diffs.append({'targetKey': key, 'relation': 'one_sided_finding',
                          'leftRefs': [x['id'] for x in l], 'rightRefs': [x['id'] for x in r],
                          'leftEvidence': l, 'rightEvidence': r,
                          'unmatchedRefs': [x['id'] for x in l or r],
                          'limitations': ['other lane has no valid record; not filled from this lane']})
            continue
        relation, axis = _relation(l, r)
        limits = []
        axis_differences = _axis_differences(l, r)
        le, re = _evidence_bindings(l), _evidence_bindings(r)
        binding_differences = [dict(binding=json.loads(k), left=sorted(le.get(k, ())), right=sorted(re.get(k, ())))
                               for k in sorted(le.keys() | re.keys()) if le.get(k) != re.get(k)]
        if binding_differences:
            limits.append('evidence_binding_differs')
        if axis:
            limits.append(f'differs:{axis}')
        if relation == 'agreement_candidate':
            la = {a for x in l for a in x.get('sourceAnchorRefs', ())}
            ra = {a for x in r for a in x.get('sourceAnchorRefs', ())}
            if la != ra:
                limits.append('evidence_differs')
            limits.append('agreement_is_not_correctness')
        if not independence_verified:
            limits.append('independence_unverified')
        left_anchors = {a for x in l for a in x.get('sourceAnchorRefs', ())}
        right_anchors = {a for x in r for a in x.get('sourceAnchorRefs', ())}
        evidence_comparison = dict(common=sorted(left_anchors & right_anchors),
                                   leftOnly=sorted(left_anchors - right_anchors),
                                   rightOnly=sorted(right_anchors - left_anchors))
        diffs.append({'targetKey': key, 'relation': relation,
                      'leftRefs': [x['id'] for x in l], 'rightRefs': [x['id'] for x in r],
                      'leftEvidence': l, 'rightEvidence': r, 'evidenceComparison': evidence_comparison,
                      'axisDifferences': axis_differences, 'evidenceBindingDifferences': binding_differences,
                      'unmatchedRefs': [], 'limitations': limits})
    extra = sorted((set(left) | set(right)) - set(targets))
    union = [x['id'] for lane in (left, right) for k in sorted(lane) for x in lane[k]]
    return {'diffs': diffs, 'matrix': matrix, 'unprocessedTargets': unprocessed,
            'unknownTargets': extra, 'rejected': {'left': left_bad, 'right': right_bad},
            'union': union, 'status': 'draft', 'approved': False}
