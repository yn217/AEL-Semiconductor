"""Read-only workbench projection of registered interaction records.

Keep typed values and observable references alongside their display labels.
The projection never creates or approves specification expectations.
"""
from collections import defaultdict
from threading import Lock

from sael.source.model_loader import digest

_INIT = Lock()


def observable_label(ref):
    return '.'.join([ref['componentRef'], *ref['instancePath'], ref['symbol']])


def literal_label(value):
    kind, raw = value['type'], value['value']
    if kind == 'integer':
        return raw
    if kind == 'bool':
        return 'bool:' + ('true' if raw else 'false')
    return kind + ':' + str(raw)


def project_case(record):
    steps = []
    for step in record['steps']:
        events = [dict(id=s['id'], observable=observable_label(s['observable']),
                       observableRef=s['observable'], phase=s['phase'], value=literal_label(s['value']),
                       typedValue=s['value']) for s in step['stimuli']]
        steps.append(dict(step, stimuli={}, stimulusEvents=events))
    expectations = []
    for entry in record['expectations']:
        spec = entry['expectation']
        kind = spec['kind']
        value = (literal_label(spec['value']) if kind == 'literal' else
                 'expression: ' + spec['text'] if kind == 'expression' else
                 None if kind in ('undefined', 'unknown') else kind)
        expectations.append(dict(entry, observable=observable_label(entry['observable']),
                                 observableRef=entry['observable'], value=value,
                                 expectationKind=kind, typedExpectation=spec,
                                 sourceAnchorRefs=spec['sourceAnchorRefs']))
    initial = ' / '.join(
        observable_label(c['observable']) + ' · ' + c['phase'] + ' · ' + c['domainRef'] + ' · ' + c['predicateText']
        for c in record['initialConditions'])
    return dict(record, initial=initial or '未記載', steps=steps, expectations=expectations)


def registered_interactions(model):
    """Compile once per immutable model, including an empty canonical result."""
    with _INIT:
        cache = getattr(model, '_registered_interaction_view', None)
        if cache is None:
            cache = model._registered_interaction_view = (Lock(), [])
    lock, result = cache
    with lock:
        if result:
            return result[0]
        from sael.combination import canonical_combination_read as canonical
        operations = canonical.records(model, 'OperationDefinition')
        records = canonical.records(model, 'InteractionCase')
        if not operations and not records:
            result.append(None)
            return None
        value = project_interactions(model, operations, records, "canonical")
        result.append(value)
        return value


def project_interactions(model, operations, records, source_kind):
    from sael.combination.interaction_preview import InteractionIndexes, _transaction_conflict
    from sael.combination.interaction_cases import validate_interaction
    cases, pairs = {}, defaultdict(set)
    for key, record in records.items():
        validate_interaction(record, operations)
        case = cases[key] = project_case(record)
        occurrences = {o['id']: o for o in case['occurrences']}
        for relation in case['relations']:
            left, right = (occurrences[relation[k]] for k in ('from', 'to'))
            a, b = left['operationId'], right['operationId']
            if relation['kind'] == 'same_edge':
                a, b = sorted((a, b))
            pairs[(relation['kind'], a, b)].add(key)
            if _transaction_conflict(left, right):
                a, b = sorted((left['operationId'], right['operationId']))
                pairs[('transaction_resource', a, b)].add(key)
    pairs = {key: tuple(sorted(ids)) for key, ids in pairs.items()}
    generation = digest([model.snapshot_id, model.profile, operations, records])
    data = dict(title='登録済み動作組合せ', operations=operations, sourceKind=source_kind)
    return (data, cases, pairs, generation, InteractionIndexes(cases, operations, pairs))

def draft_interactions(model, operations, records, overrides, revision):
    """Cache the latest local projection per immutable snapshot and draft content."""
    key = digest([revision, overrides])
    with _INIT:
        cache = getattr(model, "_interaction_draft_projection", None)
        if cache is None:
            cache = model._interaction_draft_projection = (Lock(), {})
    lock, values = cache
    with lock:
        if key not in values:
            combined = dict(records)
            combined.update(overrides)
            projection = project_interactions(model, operations, combined, "record-draft")
            for case_id in overrides:
                projection[1][case_id]["_localDraft"] = True
            values.clear()
            values[key] = projection
        return values[key]
