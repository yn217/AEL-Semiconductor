"""Typed question generation for ambiguous specification text (EXT-107 candidate).

Pure, deterministic classification of already-collected rule evidence. Output is
candidate only: nothing is confirmed, approved or written, and an expectation is
withheld (None) while any question is unresolved.
"""
from copy import deepcopy
import json


def _same_value(left, right):
    # JSON booleans and numbers are distinct specification values, even though
    # Python considers True == 1. Preserve that distinction inside objects too.
    return json.dumps(left, sort_keys=True, ensure_ascii=False, allow_nan=False) == json.dumps(
        right, sort_keys=True, ensure_ascii=False, allow_nan=False)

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
    def source_refs(rule):
        refs = rule.get('sourceRefs')
        return [ref for ref in refs if isinstance(ref, str) and ref] if isinstance(refs, (list, tuple)) else []

    evidence['sourceRefs'] = sorted({ref for r in used for ref in source_refs(r)})
    def grounded(rule):
        refs = rule.get('sourceRefs')
        return (isinstance(refs, (list, tuple)) and bool(refs)
                and all(isinstance(ref, str) and ref for ref in refs)
                and rule.get('expected') is not None)

    undecided = [r['id'] for r in used if r.get('applicable') is not True or not grounded(r)]
    for reading in interpretations:
        refs = reading.get('sourceRefs') if isinstance(reading, dict) else None
        if (not isinstance(refs, (list, tuple)) or not refs or
                not all(isinstance(ref, str) and ref for ref in refs) or
                reading.get('unresolvedRefs') or
                (probe.get('scopeDigest') and reading.get('scopeDigest') != probe['scopeDigest'])):
            undecided.append('interpretation:' + str(reading.get('id', 'unknown') if isinstance(reading, dict) else 'unknown'))
    if search_complete is not True or evidence['missingUnits'] or undecided:
        evidence['missingUnits'] += undecided
        return _finding('incomplete_search', None, 'missing_material',
                        'Search incomplete or applicability undecided', evidence)
    applicable = list(used)
    evidence['sourceRefs'] = sorted({ref for r in applicable for ref in source_refs(r)})
    priority = {}
    rule_ids = {r['id'] for r in applicable}
    for r in applicable:
        target = r.get('explicitPriority')
        if not target:
            continue
        proof = r.get('priorityEvidence')
        scope = ('targetKey', 'caseRef', 'observableRef', 'phase', 'scopeDigest')
        refs = proof.get('sourceRefs') if isinstance(proof, dict) else None
        if (target not in rule_ids or not isinstance(proof, dict) or proof.get('approved') is not True
                or proof.get('overrides') != target or not probe.get('scopeDigest')
                or any(proof.get(k) != probe.get(k) for k in scope)
                or not isinstance(refs, (list, tuple)) or not refs
                or not all(isinstance(ref, str) and ref for ref in refs)):
            evidence['missingUnits'].append('priority:' + r['id'])
            return _finding('incomplete_search', None, 'missing_material',
                            'Priority authority or scope is unverified', evidence)
        priority[r['id']] = target
        evidence.setdefault('priorityEvidence', []).append(deepcopy(proof))
        evidence['sourceRefs'] = sorted(set(evidence['sourceRefs']) | set(refs))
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
        if not any(_same_value(r['expected'], value) for value in values):
            values.append(r['expected'])
    alts = []
    for i in interpretations:
        if not any(_same_value(i['expected'], a['expected']) for a in alts):
            alts.append(i)
    if len(values) == 1 and all(_same_value(a['expected'], values[0]) for a in alts):
        derived = all(r['origin'] == 'general' for r in applicable)
        return _finding('defined_derived' if derived else 'defined_direct', values[0], None, None, evidence)
    if len(values) > 1:
        evidence['witness'] = {'ruleIds': [r['id'] for r in applicable], 'expectations': values}
        return _finding('conflict_candidate', None, 'conflicting_rules',
                        'Applicable rules give incompatible expectations', evidence)
    if len(alts) > 1 or (values and any(not _same_value(a['expected'], values[0]) for a in alts)):
        evidence['alternativeInterpretations'] = deepcopy(list(interpretations))
        return _finding('ambiguous', None, 'multiple_interpretations',
                        'Reasonable readings give different expectations', evidence)
    return _finding('missing_candidate', None, 'undefined',
                    'No approved rule defines the expectation; human confirmation required', evidence)
