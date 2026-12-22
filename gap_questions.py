"""Typed question generation for ambiguous specification text (EXT-107 candidate).

Pure, deterministic classification of already-collected rule evidence. Output is
candidate only: nothing is confirmed, approved or written, and an expectation is
withheld (None) while any question is unresolved.
"""

BASIS_ORIGINS = ('direct', 'table', 'general', 'reference', 'design_contract')
NON_BASIS_ORIGINS = ('rtl', 'test', 'ai')


def _finding(classification, expected, kind, text, evidence):
    question = None
    if kind:
        question = {'kind': kind, 'text': text, 'resolved': False, 'evidence': evidence}
    return {'classification': classification, 'expected': expected, 'question': question,
            'evidence': evidence, 'review': 'candidate'}


def classify(probe, rules, *, search_complete, missing_units=(), interpretations=()):
    """probe: targetKey, caseRef, observableRef, phase.
    rules: id, origin, approved, applicable (True/False/None), phase, expected,
    sourceRefs, optional explicitPriority (id of the approved rule it overrides).
    interpretations: [{id, expected, sourceRefs}] from independent readings.
    """
    evidence = {'probe': dict(probe), 'sourceRefs': [], 'ignoredBasis': [],
                'missingUnits': list(missing_units), 'witness': None,
                'alternativeInterpretations': []}
    if not probe.get('targetKey') or not probe.get('observableRef'):
        evidence['missingUnits'].append('target')
        return _finding('incomplete_search', None, 'target_unknown',
                        'Target or observable is not identified', evidence)
    used = []
    for rule in rules:
        if rule['origin'] not in BASIS_ORIGINS or not rule.get('approved'):
            evidence['ignoredBasis'].append(rule['id'])
        elif rule.get('applicable') is not False:
            used.append(rule)
    for rule in used:
        if rule.get('phase') != probe.get('phase'):
            raise ValueError('Rule %s phase differs from probe phase' % rule['id'])
    undecided = [r['id'] for r in used if r.get('applicable') is None]
    if not search_complete or undecided:
        evidence['missingUnits'] += undecided
        return _finding('incomplete_search', None, 'missing_material',
                        'Search incomplete or applicability undecided', evidence)
    applicable = list(used)
    evidence['sourceRefs'] = sorted({ref for r in applicable for ref in r.get('sourceRefs', ())})
    beaten = {r['explicitPriority'] for r in applicable if r.get('explicitPriority')}
    applicable = [r for r in applicable if r['id'] not in beaten]
    values = []
    for r in applicable:
        if r['expected'] not in values:
            values.append(r['expected'])
    alts = []
    for i in interpretations:
        if i['expected'] not in [a['expected'] for a in alts]:
            alts.append(i)
    if len(values) == 1 and len(alts) <= 1:
        derived = all(r['origin'] == 'general' for r in applicable)
        return _finding('defined_derived' if derived else 'defined_direct', values[0], None, None, evidence)
    if len(values) > 1:
        evidence['witness'] = {'ruleIds': [r['id'] for r in applicable], 'expectations': values}
        return _finding('conflict_candidate', None, 'conflicting_rules',
                        'Applicable rules give incompatible expectations', evidence)
    if len(alts) > 1:
        evidence['alternativeInterpretations'] = [dict(a) for a in alts]
        return _finding('ambiguous', None, 'multiple_interpretations',
                        'Reasonable readings give different expectations', evidence)
    return _finding('missing_candidate', None, 'undefined',
                    'No approved rule defines the expectation; human confirmation required', evidence)
