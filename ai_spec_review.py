"""Two-stage AI spec review (docs/80 7.3): independent A/B, union integration."""
CLASSES = ('missing_candidate', 'conflict_candidate', 'ambiguous', 'incomplete_search',
           'no_finding_candidate', 'not_applicable_candidate')
FINDING_KEYS = ('targetKey', 'ruleId', 'classification', 'affectedRefs', 'sourceAnchorRefs',
                'searchScope', 'missingUnits', 'rationale')
PEER_KEYS = frozenset({'peerResult', 'peerFindings', 'peerConclusion', 'selfAssessment',
                       'aResult', 'aFindings', 'aConclusion', 'confidence'})


class ReviewError(ValueError):
    pass


def reviewer_input(role, target_key, rule_id, source_units, allowed_materials, *, extra=None):
    """Same input for A and B; peer conclusions are refused and recorded in the manifest."""
    extra = dict(extra or {})
    leaked = sorted(PEER_KEYS & set(extra))
    if leaked:
        raise ReviewError('peer conclusion must not reach reviewer: ' + ','.join(leaked))
    if role not in ('A', 'B'):
        raise ReviewError('unknown role')
    payload = {'targetKey': target_key, 'ruleId': rule_id, 'sourceUnits': list(source_units),
               'allowedMaterials': sorted(allowed_materials), **extra}
    manifest = {'role': role, 'inputKeys': sorted(payload), 'peerConclusionIncluded': False,
                'sourceUnits': list(source_units), 'allowedMaterials': sorted(allowed_materials)}
    return payload, manifest


def normalize_finding(finding):
    missing = [k for k in FINDING_KEYS if k not in finding]
    if missing:
        raise ReviewError('finding lacks ' + ','.join(missing))
    cls = finding['classification']
    if cls not in CLASSES:
        raise ReviewError('unknown classification: %s' % (cls,))
    if cls == 'no_finding_candidate' and (finding['missingUnits'] or not finding['searchScope']):
        cls = 'incomplete_search'
    if cls in ('missing_candidate', 'conflict_candidate') and not finding['sourceAnchorRefs']:
        cls = 'incomplete_search'
    return dict(finding, classification=cls, affectedRefs=sorted(finding['affectedRefs']))


def integrate(a_findings, b_findings, mechanical=()):
    """Union of A and B; same diagnosis is bundled, one-sided findings are kept."""
    bundles = {}
    for side, findings in (('A', a_findings), ('B', b_findings)):
        for raw in findings:
            f = normalize_finding(raw)
            key = (f['targetKey'], f['ruleId'], tuple(f['affectedRefs']))
            b = bundles.setdefault(key, {'targetKey': f['targetKey'], 'ruleId': f['ruleId'],
                                         'affectedRefs': f['affectedRefs'], 'findings': {}})
            b['findings'].setdefault(side, []).append(f)
    out = []
    for b in bundles.values():
        sides = sorted(b['findings'])
        classes = sorted({f['classification'] for fs in b['findings'].values() for f in fs})
        anchors = sorted({r for fs in b['findings'].values() for f in fs for r in f['sourceAnchorRefs']})
        out.append({'targetKey': b['targetKey'], 'ruleId': b['ruleId'], 'affectedRefs': b['affectedRefs'],
                    'reportedBy': sides, 'agreement': 'both' if len(sides) == 2 else 'one_sided',
                    'classifications': classes, 'classificationDisagreement': len(classes) > 1,
                    'sourceAnchorRefs': anchors, 'findings': b['findings'],
                    'proposedDisposition': 'human_review', 'autoApproved': False})
    machine = [{'kind': m['kind'], 'evidence': m, 'independentEvidence': True} for m in mechanical]
    return {'bundles': out, 'mechanicalEvidence': machine}


def falsification_outcome(bundle, falsification_succeeded):
    """Failed falsification never rejects the candidate; it goes to human review."""
    bundle = dict(bundle)
    bundle['falsification'] = 'succeeded' if falsification_succeeded else 'failed'
    bundle['proposedDisposition'] = 'human_review'
    bundle['autoRejected'] = False
    return bundle


def review_verdict(reviewed_digest, current_digest, *, human_approved=False, revised_by_ai=False):
    """Pass requires human approval on the unchanged input; AI edits cannot create a pass."""
    if revised_by_ai or current_digest != reviewed_digest:
        return 'stale' if human_approved else 'unknown'
    return 'passed' if human_approved else 'unknown'
