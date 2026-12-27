"""Combination exploration candidates for a cache-coherency / memory-ordering contract (docs/52 §9.3).

The input is a neutral dict taken from the specification. This module only ENUMERATES combinations of
operation pairs x line relation x condition modifier, registers them as exploration candidates and links them
to verification obligations (09). It never decides a protocol rule: an expected outcome comes only from a
sourced expectation, an exclusion counts only with a reason and an anchor, and everything else stays
`unexplored` / `unknown`. `out_of_scope` (excluded with a sourced reason) is kept apart from `unexplored`.
"""
from hashlib import sha256
from itertools import combinations_with_replacement
import json

OPERATIONS = ('read', 'write', 'evict', 'refill', 'snoop')
RELATIONS = ('same_line', 'different_line')
MODIFIERS = ('dirty', 'clean', 'transient', 'conflicting_owner', 'barrier', 'agent_reset')
UNEXPLORED, OUT_OF_SCOPE = 'unexplored', 'out_of_scope'
UNKNOWN = 'unknown'


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _anchors(entry):
    anchors = entry.get('anchors')
    return sorted(set(anchors)) if isinstance(anchors, list) and anchors and all(_text(a) for a in anchors) else []


def _matches(match, item):
    for key, wanted in match.items():
        if key == 'ops':
            if not all(op in item['ops'] for op in wanted):
                return False
        elif item.get(key) != wanted:
            return False
    return True


def _check_rules(rules, name):
    _need(isinstance(rules, list), name + ' must be a list')
    for rule in rules:
        _need(isinstance(rule, dict) and isinstance(rule.get('match'), dict) and rule['match'], name + ' entry needs a match object')
        match = rule['match']
        _need(set(match) <= {'ops', 'relation', 'modifier'}, name + ' match has an unknown key')
        _need('ops' not in match or (isinstance(match['ops'], list) and set(match['ops']) <= set(OPERATIONS)),
              name + ' match.ops must list known operations')
        _need(match.get('relation', RELATIONS[0]) in RELATIONS, name + ' match.relation is unknown')
        _need(match.get('modifier', MODIFIERS[0]) in MODIFIERS, name + ' match.modifier is unknown')


def explore(model):
    _need(isinstance(model, dict), 'Model must be an object')
    _need(_text(model.get('profile')) and _text(model.get('snapshot')), 'profile and snapshot are required')
    operations = model.get('operations', [])
    _need(isinstance(operations, list) and operations, 'operations must be a non-empty list')
    _need(all(op in OPERATIONS for op in operations), 'Unknown operation kind')
    _need(len(set(operations)) == len(operations), 'operations must be unique')
    obligations = model.get('obligations', [])
    _check_rules(obligations, 'obligations')
    _need(all(_text(o.get('id')) for o in obligations), 'Each obligation needs an id')
    exclusions = model.get('exclusions', [])
    _check_rules(exclusions, 'exclusions')
    expectations = model.get('expectations', [])
    _check_rules(expectations, 'expectations')
    evidence = model.get('evidence', [])
    _need(isinstance(evidence, list), 'evidence must be a list')

    rejected = []
    valid_exclusions = []
    for entry in exclusions:
        if _text(entry.get('reason')) and _anchors(entry):
            valid_exclusions.append(entry)
        else:
            rejected.append(dict(kind='exclusion', match=entry['match'], reason='exclusion needs a reason and an anchor'))
    valid_expectations = []
    for entry in expectations:
        if _text(entry.get('outcome')) and _anchors(entry):
            valid_expectations.append(entry)
        else:
            rejected.append(dict(kind='expectation', match=entry['match'], reason='expectation needs an outcome and an anchor'))
    valid_evidence = []
    for entry in evidence:
        if isinstance(entry, dict) and _text(entry.get('combinationId')) and entry.get('result') in ('pass', 'fail') \
                and _text(entry.get('profile')) and _text(entry.get('snapshot')):
            valid_evidence.append(entry)
        else:
            rejected.append(dict(kind='evidence', reason='evidence needs combinationId, pass/fail result, profile and snapshot'))

    items = []
    ordered = [op for op in OPERATIONS if op in operations]
    for pair in combinations_with_replacement(ordered, 2):
        for relation in RELATIONS:
            for modifier in MODIFIERS:
                item = dict(ops=list(pair), relation=relation, modifier=modifier, profile=model['profile'],
                            snapshot=model['snapshot'], sameLineConflict=relation == 'same_line')
                seed = json.dumps([model['profile'], item['ops'], relation, modifier], separators=(',', ':'))
                item['id'] = 'COH-' + sha256(seed.encode()).hexdigest()[:16].upper()
                exclusion = next((e for e in valid_exclusions if _matches(e['match'], item)), None)
                if exclusion:
                    item.update(status=OUT_OF_SCOPE, reason=exclusion['reason'], sourceAnchorRefs=_anchors(exclusion))
                else:
                    item.update(status=UNEXPLORED, reason=None, sourceAnchorRefs=[])
                refs = sorted(o['id'] for o in obligations if _matches(o['match'], item))
                item['obligationRefs'] = refs
                item['obligationMapped'] = bool(refs)
                outcomes = {e['outcome'] for e in valid_expectations if _matches(e['match'], item)}
                item['expected'] = outcomes.pop() if len(outcomes) == 1 else UNKNOWN
                item['expectationConflict'] = len(outcomes) > 1
                item['applicability'] = 'not_applicable' if item['status'] == OUT_OF_SCOPE else UNKNOWN
                item['reachability'] = UNKNOWN
                recorded = [e for e in valid_evidence if e['combinationId'] == item['id']]
                current = [e for e in recorded if e['profile'] == model['profile'] and e['snapshot'] == model['snapshot']]
                item['evidence'] = 'current' if current else ('stale' if recorded else 'none')
                item['evidenceResults'] = sorted({e['result'] for e in current})
                item['reviewState'] = 'candidate'
                items.append(item)

    summary = dict(total=len(items),
                   unexplored=sum(i['status'] == UNEXPLORED for i in items),
                   outOfScope=sum(i['status'] == OUT_OF_SCOPE for i in items),
                   unmappedToObligation=sum(not i['obligationMapped'] and i['status'] == UNEXPLORED for i in items),
                   expectationUnknown=sum(i['expected'] == UNKNOWN for i in items),
                   reachabilityUnknown=sum(i['reachability'] == UNKNOWN for i in items),
                   evidenceCurrent=sum(i['evidence'] == 'current' for i in items),
                   evidenceStale=sum(i['evidence'] == 'stale' for i in items))
    summary['complete'] = summary['unexplored'] == 0
    return dict(profile=model['profile'], snapshot=model['snapshot'], items=items, rejectedRules=rejected, summary=summary)


def is_current(result, profile, snapshot):
    return result.get('profile') == profile and result.get('snapshot') == snapshot


def model_from_candidate(doc, obligations=(), exclusions=(), expectations=(), evidence=()):
    """Neutral explore() input from a validated docs/52 9.1 candidate; rules and evidence come only from the caller."""
    kinds = list(dict.fromkeys(op['kind'] for op in doc.get('operations', [])))
    return dict(profile=doc['profileId'], snapshot=doc['snapshotId'], operations=kinds,
                obligations=list(obligations), exclusions=list(exclusions),
                expectations=list(expectations), evidence=list(evidence))
