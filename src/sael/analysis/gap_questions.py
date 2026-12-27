"""Typed question generation for ambiguous specification text (EXT-107 candidate).

Pure, deterministic classification of already-collected rule evidence. Output is
candidate only: nothing is confirmed, approved or written, and an expectation is
withheld (None) while any question is unresolved.
"""
from copy import deepcopy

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
    interpretations = tuple(interpretations)
    evidence = {'probe': deepcopy(probe), 'sourceRefs': [], 'ignoredBasis': [],
                'missingUnits': list(missing_units), 'witness': None,
                'alternativeInterpretations': deepcopy(list(interpretations))}
    if any(not probe.get(k) for k in ('targetKey', 'caseRef', 'observableRef', 'phase')):
        evidence['missingUnits'].append('target')
        return _finding('incomplete_search', None, 'target_unknown',
                        'Target or observable is not identified', evidence)
    used = []
    for rule in rules:
        if rule['origin'] not in BASIS_ORIGINS or rule.get('approved') is not True:
            evidence['ignoredBasis'].append(rule['id'])
        elif rule.get('applicable') is not False:
            used.append(rule)
    for rule in used:
        if rule.get('phase') != probe.get('phase'):
            raise ValueError('Rule %s phase differs from probe phase' % rule['id'])
    evidence['sourceRefs'] = sorted({ref for r in used for ref in r.get('sourceRefs', ())})
    undecided = [r['id'] for r in used if r.get('applicable') is not True]
    if search_complete is not True or undecided:
        evidence['missingUnits'] += undecided
        return _finding('incomplete_search', None, 'missing_material',
                        'Search incomplete or applicability undecided', evidence)
    applicable = list(used)
    evidence['sourceRefs'] = sorted({ref for r in applicable for ref in r.get('sourceRefs', ())})
    priority = {r['id']: r['explicitPriority'] for r in applicable if r.get('explicitPriority')}
    visited = set()
    for start in priority:
        path, node = set(), start
        while node in priority and node not in visited:
            if node in path:
                evidence['witness'] = {'priorityCycle': sorted(path)}
                return _finding('conflict_candidate', None, 'conflicting_rules',
                                'Rule priorities contain a cycle', evidence)
            path.add(node)
            node = priority[node]
        visited.update(path)
    beaten = set(priority.values())
    applicable = [r for r in applicable if r['id'] not in beaten]
    values = []
    for r in applicable:
        if r['expected'] not in values:
            values.append(r['expected'])
    alts = []
    for i in interpretations:
        if i['expected'] not in [a['expected'] for a in alts]:
            alts.append(i)
    if len(values) == 1 and all(a['expected'] == values[0] for a in alts):
        derived = all(r['origin'] == 'general' for r in applicable)
        return _finding('defined_derived' if derived else 'defined_direct', values[0], None, None, evidence)
    if len(values) > 1:
        evidence['witness'] = {'ruleIds': [r['id'] for r in applicable], 'expectations': values}
        return _finding('conflict_candidate', None, 'conflicting_rules',
                        'Applicable rules give incompatible expectations', evidence)
    if len(alts) > 1 or (values and any(a['expected'] != values[0] for a in alts)):
        evidence['alternativeInterpretations'] = deepcopy(list(interpretations))
        return _finding('ambiguous', None, 'multiple_interpretations',
                        'Reasonable readings give different expectations', evidence)
    return _finding('missing_candidate', None, 'undefined',
                    'No approved rule defines the expectation; human confirmation required', evidence)
