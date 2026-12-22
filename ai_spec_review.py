"""80章 7.2: FindingCandidate の正規化。判定は候補であり、欠落の確定ではない。"""

CLASSIFICATIONS = ('missing_candidate', 'conflict_candidate', 'ambiguous',
                   'incomplete_search', 'no_finding_candidate', 'not_applicable_candidate')
_TEXT = ('targetKey', 'ruleId', 'rationale', 'proposedDisposition')
_LISTS = ('affectedRefs', 'sourceAnchorRefs', 'missingUnits', 'alternativeInterpretations')
_COUNTEREXAMPLE = ('precondition', 'action', 'timing', 'expectedDifference', 'basis')
_DEFINITIVE = ('missing_candidate', 'conflict_candidate', 'no_finding_candidate',
               'not_applicable_candidate')


def _blank(value):
    return not isinstance(value, str) or not value.strip()


def normalize_finding(raw, *, known_anchors=None):
    """Return {'ok', 'finding', 'errors'}. 不正入力は拒否し、根拠不足は弱い分類へ下げる。"""
    errors = []
    if not isinstance(raw, dict):
        return {'ok': False, 'finding': None, 'errors': ['finding must be an object']}
    for key in _TEXT:
        if _blank(raw.get(key)):
            errors.append(key + ' is required')
    for key in _LISTS:
        if not isinstance(raw.get(key), list):
            errors.append(key + ' must be a list')
    classification = raw.get('classification')
    if classification not in CLASSIFICATIONS:
        errors.append('unknown classification: ' + repr(classification))
    scope = raw.get('searchScope')
    if scope is not None and not isinstance(scope, dict):
        errors.append('searchScope must be an object')
    example = raw.get('counterexample')
    if example is not None:
        if not isinstance(example, dict):
            errors.append('counterexample must be an object')
        else:
            errors.extend('counterexample.' + key + ' is required'
                          for key in _COUNTEREXAMPLE if _blank(example.get(key)))
    anchors = raw.get('sourceAnchorRefs')
    if known_anchors is not None and isinstance(anchors, list):
        errors.extend('sourceAnchorRef not found: ' + str(ref)
                      for ref in anchors if ref not in known_anchors)
    if errors:
        return {'ok': False, 'finding': None, 'errors': errors}

    effective, reasons = classification, []
    if raw['missingUnits'] and classification in _DEFINITIVE:
        effective = 'incomplete_search'
        reasons.append('missingUnits not retrieved; finding is not asserted')
    elif not scope and classification in _DEFINITIVE:
        effective = 'incomplete_search'
        reasons.append('searchScope unknown; finding is not asserted')
    elif classification == 'conflict_candidate' and example is None:
        effective = 'ambiguous'
        reasons.append('conflict without counterexample is unconfirmed')
    elif classification == 'missing_candidate' and not raw['sourceAnchorRefs']:
        effective = 'incomplete_search'
        reasons.append('no source anchor for missing_candidate')
    finding = {key: raw[key] for key in _TEXT + _LISTS}
    finding.update(classification=effective, searchScope=scope or None, confirmed=False)
    if example is not None:
        finding['counterexample'] = dict(example)
    if effective != classification:
        finding['requestedClassification'] = classification
        finding['downgradeReasons'] = reasons
    return {'ok': True, 'finding': finding, 'errors': []}
