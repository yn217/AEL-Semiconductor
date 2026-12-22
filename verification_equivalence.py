"""PatternSignature normalization (docs/82 7.1) and pair classification (docs/82 7.2).

Missing evidence yields "unknown" in both."""
import hashlib
import json
import re

FIELDS = ("profileId", "scopeRef", "preconditionRefs", "stimulusSequence", "temporalRelations",
          "resourceRelations", "expectedChecks", "obligationRefs", "semanticVersion")
LIST_FIELDS = ("preconditionRefs", "stimulusSequence", "temporalRelations", "resourceRelations",
               "expectedChecks", "obligationRefs")
STRING_FIELDS = ("profileId", "scopeRef", "semanticVersion")
NATURAL_KEYS = ("text", "description", "naturalLanguage")
REF_KEYS = ("from", "to")
SYMMETRIC_KINDS = ("same_edge",)


def _is_ref_key(key):
    return key in REF_KEYS or key.endswith("Ref") or key.endswith("Refs")


def _collect_ids(value, ids):
    if isinstance(value, dict):
        if isinstance(value.get("id"), str) and value["id"] not in ids:
            ids[value["id"]] = "#%d" % len(ids)
        for child in value.values():
            _collect_ids(child, ids)
    elif isinstance(value, list):
        for child in value:
            _collect_ids(child, ids)


def _rewrite(value, ids, key=None):
    if isinstance(value, dict):
        out = {k: _rewrite(v, ids, k) for k, v in value.items() if k != "id"}
        if out.get("kind") in SYMMETRIC_KINDS and all(isinstance(out.get(k), str) for k in REF_KEYS):
            out["from"], out["to"] = sorted((out["from"], out["to"]))
        return out
    if isinstance(value, list):
        return [_rewrite(v, ids, key) for v in value]
    if isinstance(value, str) and key is not None and _is_ref_key(key):
        return ids.get(value, value)
    return value


def _search_text(value, parts):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in NATURAL_KEYS and isinstance(child, str):
                parts.append(re.sub(r"\s+", " ", child).strip())
            else:
                _search_text(child, parts)
    elif isinstance(value, list):
        for child in value:
            _search_text(child, parts)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _unknown(diagnostics):
    return dict(status="unknown", canonical=None, digest=None, searchKey=None, diagnostics=diagnostics)


def normalize_signature(signature):
    """Return {status, canonical, digest, searchKey, diagnostics}.

    status is "ok" or "unknown". Ordered arrays are never reordered; only
    same_edge relation endpoints are sorted. IDs are replaced by first-appearance
    labels. Natural-language text stays verbatim in the digest; its
    whitespace-normalized form goes only to searchKey (retrieval aid).
    """
    diagnostics = []
    if not isinstance(signature, dict):
        diagnostics.append("signature is not an object")
    else:
        for name in FIELDS:
            if name not in signature:
                diagnostics.append("missing field: " + name)
        for name in STRING_FIELDS:
            if name in signature and not (isinstance(signature[name], str) and signature[name]):
                diagnostics.append("invalid field: " + name)
        for name in LIST_FIELDS:
            if name in signature and not isinstance(signature[name], list):
                diagnostics.append("invalid field: " + name)
        for name in sorted(set(signature) - set(FIELDS)):
            diagnostics.append("unexpected field: " + name)
    if diagnostics:
        return _unknown(diagnostics)
    try:
        ids = {}
        for name in LIST_FIELDS:
            _collect_ids(signature[name], ids)
        canonical = {name: _rewrite(signature[name], ids, name) for name in FIELDS}
        text = _json(canonical)
    except (TypeError, ValueError) as error:
        return _unknown(["not canonicalizable: %s" % error])
    parts = []
    _search_text(signature, parts)
    return dict(status="ok", canonical=canonical,
                digest=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                searchKey=" ".join(parts), diagnostics=[])


def compare_exact(left, right):
    """exact only on identical digests; otherwise unknown/not_exact, never a guess."""
    a, b = normalize_signature(left), normalize_signature(right)
    if a["status"] != "ok" or b["status"] != "ok":
        return dict(result="unknown", differingFields=[], diagnostics=a["diagnostics"] + b["diagnostics"])
    if a["digest"] == b["digest"]:
        return dict(result="exact", differingFields=[], diagnostics=[])
    diff = [n for n in FIELDS if a["canonical"][n] != b["canonical"][n]]
    return dict(result="not_exact", differingFields=diff, diagnostics=[])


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
