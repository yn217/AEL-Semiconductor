"""Read-only, bounded manual interaction scenarios for the Workbench."""
from functools import lru_cache
from collections import defaultdict, OrderedDict
from threading import Lock
import json
from hashlib import sha256
from model_loader import safe_path
from preview_file import read_preview
from interaction_cases import (validate_interaction, interaction_diagnostics, sequence_diagnostics,
                               occurrence_labels, resource_pair_state, transaction_label, opc_diagnostics,
                               classify_interaction_pairs, resolve_resource_relations, OPC_NOT_DERIVED)
from combination_preview import related_links, related_patterns, related_execution_evidence
from gap_review import GapConflict, candidate_id
from exploration_plan import scope_statement

_gap_cache_lock = Lock()
_status_cache_lock = Lock()
SYMMETRIC_KINDS = ('same_edge', 'transaction_resource')


def _transaction_conflict(left, right, root=lambda label: label):
    """Known different transactions, or a shared resource unless both are the same known transaction."""
    lt, rt = transaction_label(left), transaction_label(right)
    if lt is not None and lt == rt:
        return False
    if lt is not None and rt is not None:
        return True
    return bool({root(label) for label in occurrence_labels(left)} &
                {root(label) for label in occurrence_labels(right)})


def _gap_index(model, cases, pairs, digest):
    """Cache snapshot-specific diagnostics for repeated filtered list queries."""
    key = (model.snapshot_id, model.profile, digest, id(model.records),
           id(getattr(model, 'resolved', None)), id(getattr(model, 'anchor_spans', None)))
    with _gap_cache_lock:
        cache = getattr(model, '_interaction_gap_cache', None)
        if cache is None:
            cache = model._interaction_gap_cache = OrderedDict()
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
    gaps = {key: tuple(case_gaps(model, case)) for key, case in cases.items()}
    result = (gaps, tuple(key for key in sorted(cases) if gaps[key]),
              {pair: tuple(key for key in ids if gaps[key]) for pair, ids in pairs.items()})
    with _gap_cache_lock:
        cache[key] = result
        cache.move_to_end(key)
        while len(cache) > 4:
            cache.popitem(last=False)
    return result


def resource_relation_window(relations, index, labels):
    """Include same-resource chains and their incident declarations for visible labels."""
    pending = list(labels)
    seen = set(labels)
    selected = set()
    while pending:
        label = pending.pop()
        for i in index.get(label, ()):
            selected.add(i)
            relation = relations[i]
            if relation['kind'] == 'same':
                for other in (relation['leftLabel'], relation['rightLabel']):
                    if other not in seen:
                        seen.add(other)
                        pending.append(other)
    return [relations[i] for i in sorted(selected)]


def _cross_domain(steps):
    return len({step['domainRef'] for step in steps}) > 1


def _case_index(case):
    steps = sorted(case['steps'], key=lambda step: step['edge'])
    positions = {step['id']: i for i, step in enumerate(steps)}
    occurrences = {o['id']: o for o in case['occurrences']}
    observations, actions, relations, resources = (defaultdict(list) for _ in range(4))
    for i, e in enumerate(case['expectations']):
        observations[e['stepRef']].append(i)
    for i, o in enumerate(case['occurrences']):
        actions[o['stepRef']].append(i)
    for i, relation in enumerate(case['relations']):
        for step in {occurrences[relation[k]]['stepRef']
                     for k in ('from', 'to', 'fromEnd', 'toEnd') if k in relation}:
            relations[step].append(i)
    for i, relation in enumerate(case.get('resourceRelations', [])):
        for label in {relation['leftLabel'], relation['rightLabel']}:
            resources[label].append(i)
    sequence = sequence_diagnostics(steps, case['expectations'])
    sequence_by_id = defaultdict(list)
    for i, finding in enumerate(sequence):
        for key in finding['expectationIds']:
            sequence_by_id[key].append(i)
    expectation_positions = {e['id']: i for i, e in enumerate(case['expectations'])}
    root, distinct = resolve_resource_relations(case)
    resource_roots = {binding['label']: root(binding['label']) for binding in case.get('resourceBindings', [])}
    distinct_neighbors = defaultdict(set)
    for pair in distinct:
        left, right = tuple(pair)
        distinct_neighbors[left].add(right)
        distinct_neighbors[right].add(left)
    return (steps, positions, occurrences, observations, actions, relations, resources,
            sequence, sequence_by_id, expectation_positions, resource_roots, distinct_neighbors)


class InteractionIndexes(dict):
    """Snapshot-local indexes shared by matrix and case-list pages."""
    def __init__(self, cases, operations, pairs):
        super().__init__((key, _case_index(case)) for key, case in cases.items())
        self.operations = sorted(operations)
        # transaction_resource is not in the API relation contract until it is reviewed.
        self.relation_kinds = sorted({key[0] for key in pairs} - {'transaction_resource'})
        self.case_ids = tuple(sorted(cases))
        def operation_count(case):
            # Multiple phases of one operation/transaction are one action.
            # Missing transaction IDs cannot establish separate instances.
            return len({(o['operationId'], o.get('transactionLabel', o.get('transactionRef')))
                        for o in case['occurrences']})
        self.multi_ids = tuple(key for key in self.case_ids if operation_count(cases[key]) >= 3)
        self.multi_by_operation = defaultdict(set)
        self.case_operations = {}
        for key in self.multi_ids:
            ops = tuple(sorted({o['operationId'] for o in cases[key]['occurrences']}))
            self.case_operations[key] = ops
            for op in ops:
                self.multi_by_operation[op].add(key)

    def multi_cases(self, operations):
        if not operations:
            return self.multi_ids
        matches = [self.multi_by_operation.get(op, set()) for op in operations]
        return tuple(sorted(set.intersection(*matches)))


@lru_cache(maxsize=4)
def _compile(raw):
    data = json.loads(raw)
    cases, pairs = {}, defaultdict(set)
    for case in data['cases']:
        if case['id'] in cases:
            raise ValueError('Duplicate interaction case')
        validate_interaction(case, data['operations'])
        steps = {s['id'] for s in case['steps']}
        for expectation in case['expectations']:
            if expectation['phase'] not in ('pre', 'sample', 'post') or expectation['stepRef'] not in steps:
                raise ValueError('Invalid observation phase or step')
            if not isinstance(expectation['sourceAnchorRefs'], list):
                raise ValueError('Invalid source references')
        occurrences = {o['id']: o for o in case['occurrences']}
        root, _ = resolve_resource_relations(case)
        for relation in case['relations']:
            left_occ, right_occ = (occurrences[relation[k]] for k in ('from', 'to'))
            left, right = left_occ['operationId'], right_occ['operationId']
            if relation['kind'] == 'same_edge':
                left, right = sorted((left, right))
            pairs[(relation['kind'], left, right)].add(case['id'])
            if _transaction_conflict(left_occ, right_occ, root):
                first, second = sorted((left_occ['operationId'], right_occ['operationId']))
                pairs[('transaction_resource', first, second)].add(case['id'])
        cases[case['id']] = case
    indexes = InteractionIndexes(cases, data['operations'], pairs)
    return data, cases, {key: tuple(sorted(ids)) for key, ids in pairs.items()}, indexes


def relation_pairs(case, kind=None, left=None, right=None):
    """Distinct (operation, transaction) pairs of a case's relations.

    The same operation in two transactions is two different pairs, and `before` keeps its
    direction. Only same_edge is symmetric. A missing transactionRef stays None: it is
    never guessed from names or order.
    """
    occurrences = {o['id']: o for o in case['occurrences']}
    step_indexes = {step['id']: i for i, step in enumerate(case.get('steps', []))}
    root, distinct = resolve_resource_relations(case)
    result, grouped = [], {}
    for relation_index, relation in enumerate(case['relations']):
        def endpoint(occurrence):
            labels = occurrence_labels(occurrence)
            return dict(operationId=occurrence['operationId'],
                        transactionRef=transaction_label(occurrence),
                        resourceLabel=labels[0] if len(labels) == 1 else None)
        left_occ, right_occ = (occurrences[relation[k]] for k in ('from', 'to'))
        resource = resource_pair_state(occurrence_labels(left_occ), occurrence_labels(right_occ), root, distinct)
        if resource == 'unbound':
            resource = None
        kinds = [relation['kind']]
        if _transaction_conflict(left_occ, right_occ, root):
            kinds.append('transaction_resource')
        for current in kinds:
            ends = [endpoint(left_occ), endpoint(right_occ)]
            if current in SYMMETRIC_KINDS:
                ends.sort(key=lambda e: (e['operationId'], e['transactionRef'] or ''))
            if kind and (current, ends[0]['operationId'], ends[1]['operationId']) != (kind, left, right):
                continue
            label = lambda e: e['operationId'] + ('[' + e['transactionRef'] + ']' if e['transactionRef'] else '')
            pair_id = f"{current}:{label(ends[0])}>{label(ends[1])}"
            if resource is not None:
                pair_id += '@' + resource
            if pair_id not in grouped:
                grouped[pair_id] = dict(id=pair_id, kind=current, left=ends[0], right=ends[1],
                                        resource=resource, members=[])
                result.append(grouped[pair_id])
            # The matrix key groups semantic pairs. Keep every original relation and
            # occurrence, including direction, phases, offsets and resource bindings.
            grouped[pair_id]['members'].append(dict(caseId=case['id'], relationIndex=relation_index,
                relation=dict(relation), fromOccurrence=dict(left_occ), toOccurrence=dict(right_occ),
                fromStepIndex=step_indexes.get(left_occ.get('stepRef')),
                toStepIndex=step_indexes.get(right_occ.get('stepRef'))))
    return sorted(result, key=lambda p: p['id'])


def load_interaction(model, indexed=False):
    path = safe_path(model.root, 'analysis/interaction-preview.json')
    raw, digest = read_preview(path)
    data, cases, pairs, indexes = _compile(raw)
    if data['profileId'] != model.profile:
        raise ValueError('Interaction preview profile differs')
    result = data, cases, pairs, digest
    return (*result, indexes) if indexed else result


def interaction_observation(model, case_id, expectation_id):
    _, cases, _, digest = load_gap_interaction(model)
    case = cases.get(case_id)
    if not case:
        raise KeyError('Unknown interaction case')
    matches = [e for e in case['expectations'] if e['id'] == expectation_id]
    if len(matches) != 1:
        raise KeyError('Unknown or ambiguous expectation')
    return matches[0], digest


def _expectation_basis(item):
    """Read the canonical nested expectation or the legacy preview's basis."""
    return item.get('sourceAnchorRefs', item.get('expectation', {}).get('sourceAnchorRefs', ()))


def _spec_anchors(model, case):
    """Resolve the same specification basis for list filters and gap records."""
    anchors = {}
    for key in {a for e in case['expectations'] for a in _expectation_basis(e)}:
        record = model.records.get(key)
        if (record and record['kind'] == 'Anchor' and key in model.resolved and key in model.anchor_spans
                and model.records.get(record['artifact'], {}).get('artifactKind') == 'spec'):
            anchors[key] = True
    return anchors


def case_gaps(model, case):
    """Spec-side gap codes for one case; empty means every expectation is stated and anchored.

    A case without any expectation is its own gap: absence is never read as PASS.
    """
    if not case['expectations']:
        return ['no_expectation']
    findings = interaction_findings(model, case)
    return sorted({f['code'] for f in findings})


GAP_GROUPS = {
    'no_expectation': 'undefined', 'missing_value': 'undefined',
    'missing_basis': 'basis_unconfirmed', 'unresolved_basis': 'basis_unconfirmed',
    'conflicting_literals': 'conflict', 'discontinuous_literals': 'conflict',
    'unknown_expected': 'unknown',
}
# A missing expectation is only a candidate: spec_missing needs a confirmed search scope (docs/33 10.2),
# which this derivation does not have, so it is classed as evidence_unconfirmed.
GAP_KINDS = {'undefined': 'missing_expected', 'conflict': 'conflicting_rules', 'basis_unconfirmed': 'evidence_unconfirmed',
             'unknown': 'evidence_unconfirmed'}
GAP_CLASSES = {'undefined': 'evidence_unconfirmed', 'basis_unconfirmed': 'evidence_unconfirmed', 'conflict': 'conflict',
               'unknown': 'evidence_unconfirmed'}


def load_gap_interaction(model):
    """Use registered records for gap review when present; never mix preview and canonical bases."""
    from sael.combination.interaction_view import registered_interactions
    return registered_interactions(model) or load_interaction(model)


def interaction_findings(model, case):
    """Keep typed unknown, undefined, and literal evidence distinct in gap review."""
    anchors = _spec_anchors(model, case)
    if case.get('kind') != 'InteractionCase':
        return (interaction_diagnostics(case['expectations'], anchors) +
                sequence_diagnostics(case['steps'], case['expectations']))
    findings, literals, numeric = [], defaultdict(list), []
    for item in case['expectations']:
        spec, key = item['expectation'], item['id']
        kind = spec['kind']
        if kind in ('undefined', 'unknown'):
            findings.append(dict(code='missing_value' if kind == 'undefined' else 'unknown_expected', expectationIds=[key]))
        refs = spec['sourceAnchorRefs']
        if not refs or any(ref not in anchors for ref in refs):
            findings.append(dict(code='missing_basis' if not refs else 'unresolved_basis', expectationIds=[key]))
        if kind == 'literal':
            value = spec['value']
            identity = json.dumps(item.get('observableRef', item['observable']), sort_keys=True, separators=(',', ':'))
            point = (item['stepRef'], item['phase'], identity)
            literals[point].append((key, json.dumps(value, sort_keys=True)))
            if value['type'] == 'integer':
                numeric.append(dict(item, observable=identity, value=value['value']))
    for entries in literals.values():
        if len({value for _, value in entries}) > 1:
            findings.append(dict(code='conflicting_literals', expectationIds=sorted(key for key, _ in entries)))
    return findings + sequence_diagnostics(case['steps'], numeric)


def gap_candidates(model, group=None, *, case_id=None):
    """Derive unreviewed GapRecord candidates from interaction cases.

    The three groups stay separate: a missing statement (undefined), a stated but
    unconfirmed source basis, and conflicting statements. Nothing here is confirmed,
    approved or resolved; reviewState is always candidate and disposition open.
    """
    _, cases, _, digest = load_gap_interaction(model)
    records, seen_ids = [], set()
    if case_id is not None and case_id not in cases:
        raise KeyError('Unknown interaction case')
    for case_id in ([case_id] if case_id is not None else sorted(cases)):
        case = cases[case_id]
        expectations = case['expectations']
        by_id = {e['id']: (i, e) for i, e in enumerate(expectations)}
        if not expectations:
            findings = [dict(code='no_expectation', expectationIds=[])]
        else:
            findings = interaction_findings(model, case)
        for finding in findings:
            kind = GAP_GROUPS[finding['code']]
            if group and kind != group:
                continue
            refs = sorted(finding['expectationIds'])
            selected = [e for _, e in sorted(by_id[key] for key in refs)]
            def evidence(e):
                return e['expectation'] if case.get('kind') == 'InteractionCase' else e
            basis = sorted({a for e in selected for a in _expectation_basis(e)})
            ident = candidate_id(case_id, finding['code'], refs, basis)
            if ident in seen_ids:
                raise GapConflict('Ambiguous gap identity')
            seen_ids.add(ident)
            records.append(dict(
                id=ident, group=kind, gapClass=GAP_CLASSES[kind], kind=GAP_KINDS[kind],
                code=finding['code'], caseRefs=[case_id], expectationRefs=refs, sourceAnchorRefs=basis,
                expectations=[dict(id=e['id'], stepRef=e['stepRef'], phase=e['phase'], observable=e['observable'],
                                   value=evidence(e).get('value'), sourceAnchorRefs=_expectation_basis(e),
                                   **({'typedExpectation': e['expectation'], 'observableRef': e['observable']}
                                      if case.get('kind') == 'InteractionCase' else {}))
                              for e in selected],
                priorityBasis=None,
                snapshotId=model.snapshot_id, profileId=model.profile, interactionDigest=digest,
                reviewState='candidate', disposition='open', generated=True))
    return records


def _case_opc(model, cases, operations, digest, case_id):
    """OPC review candidates per case, cached per snapshot so timeline windows never rescan the case."""
    key = (model.snapshot_id, model.profile, digest, case_id)
    cache = getattr(model, '_interaction_opc_cache', None)
    if cache is None:
        cache = model._interaction_opc_cache = {}
    if key not in cache:
        case = cases[case_id]
        findings = opc_diagnostics(case, operations)
        anchored = [e['id'] for e in case['expectations'] if _expectation_basis(e)]
        if anchored and case_status(model, case)['plan']['state'] != 'planned':
            findings.append(dict(code='OPC-09', caseId=case_id, reviewState='candidate', occurrenceIds=[],
                                 phaseIds=[], stepRef=None, expectationIds=anchored))
        cache[key] = findings
    return list(cache[key])


def _case_assessments(model, cases, gaps):
    """Memoised per-case axes for matrix cells. Each axis is counted on its own, never summed."""
    memo = {}

    def assess(key):
        if key not in memo:
            groups = {GAP_GROUPS[code] for code in gaps[key]}
            memo[key] = dict(undefined='undefined' in groups, basisUnconfirmed='basis_unconfirmed' in groups,
                             conflict='conflict' in groups,
                             unassigned=case_status(model, cases[key])['plan']['state'] != 'planned')
        return memo[key]
    return assess


def _cell_breakdown(assess, keys):
    counts = dict(undefined=0, basisUnconfirmed=0, conflict=0, unassigned=0)
    for key in keys:
        for axis, flagged in assess(key).items():
            counts[axis] += flagged
    return counts


def interaction_page(model, *, start=0, size=50, case_id=None, matrix=None, pair=None, multi_ops=None, gaps_only=False,
                     draft_revision=None, execution=None, specification=None, record_revision=None):
    execution_states = ('all', 'not_run', 'stale', 'fail', 'pass', 'partial', 'inconclusive')
    if execution is not None and execution not in execution_states:
        raise ValueError('Invalid execution filter')
    if specification not in (None, 'all', 'stated', 'undefined', 'basis_unconfirmed', 'conflict', 'unknown'):
        raise ValueError('Invalid specification filter')
    if record_revision is not None:
        if draft_revision is not None:
            raise ValueError("Conflicting draft contexts")
        from sael.combination.interaction_record_drafts import load, source, DecisionDraftConflict
        from sael.combination.interaction_view import draft_interactions
        draft = load(model)
        if draft["revision"] != record_revision or draft["stale"]:
            raise DecisionDraftConflict("Interaction record draft unavailable")
        operations, records, _ = source(model)
        data, cases, pairs, preview_digest, indexes = draft_interactions(
            model, operations, records, draft["records"], record_revision)
    elif draft_revision is None:
        from sael.combination.interaction_view import registered_interactions
        registered = registered_interactions(model)
        data, cases, pairs, preview_digest, indexes = registered or load_interaction(model, indexed=True)
    else:
        import interaction_drafts
        candidate = interaction_drafts.load(model)
        if candidate['revision'] != draft_revision or candidate.get('stale'):
            raise interaction_drafts.InteractionDraftConflict('Current draft unavailable')
        raw = interaction_drafts._encode(candidate['table']).encode()
        data, cases, pairs, indexes = _compile(raw)
        preview_digest = sha256(raw).hexdigest()
    if type(start) is not int or start < 0 or type(size) is not int or not 1 <= size <= 100:
        raise ValueError('Invalid interaction page')
    common = dict(title=data['title'], sourceKind=data.get('sourceKind', 'candidate'),
                  snapshotId=model.snapshot_id, profileId=model.profile,
                  projectId=getattr(model, 'config', {}).get('projectId'), previewDigest=preview_digest)
    statuses = {}

    def state_of(key):
        if key not in statuses:
            full = case_status(model, cases[key])
            statuses[key] = dict(execution=full['execution']['state'], plan=full['plan']['state'],
                                 specification=full['specification']['state'],
                                 specificationGroups=full['specification'].get('groups', []))
        return statuses[key]

    def select(ids):
        if execution in (None, 'all') and specification in (None, 'all'):
            return ids
        def matches(key):
            status = state_of(key)
            if execution not in (None, 'all') and status['execution'] != execution:
                return False
            if specification in (None, 'all'):
                return True
            return (status['specification'] == specification or specification in status['specificationGroups'])
        return type(ids)(key for key in ids if matches(key))

    def with_state(entry):
        if execution is not None or specification is not None:
            entry['status'] = state_of(entry['id'])
        return entry
    if multi_ops is not None:
        if (matrix is not None or pair is not None or case_id is not None or len(multi_ops) > 8
                or len(set(multi_ops)) != len(multi_ops) or any(op not in data['operations'] for op in multi_ops)):
            raise ValueError('Invalid operation filter')
        ids = indexes.multi_cases(multi_ops)
        gaps = None
        if gaps_only:
            gaps, _, _ = _gap_index(model, cases, pairs, preview_digest)
            ids = tuple(key for key in ids if gaps[key])
        ids = select(ids)
        skeleton_scope = scope_statement(len(indexes.operations))
        # Decimal strings preserve exact counts in browsers for large catalogs.
        for entry in skeleton_scope['enumerated'] + skeleton_scope['notEnumerated']:
            if entry['count'] is not None:
                entry['count'] = str(entry['count'])
        return dict(common, total=len(ids), next=start+size if start+size < len(ids) else None,
                    coverage=dict(mode='manual_registration', explored=len(indexes.multi_ids), maxOperations=8,
                                  unexpandedRange='not_enumerated', searchBound=None,
                                  catalogSkeletonScope=skeleton_scope),
                    cases=[with_state(dict(id=key, title=cases[key]['title'], operations=indexes.case_operations[key],
                                occurrenceCount=len({(o['operationId'], o.get('transactionRef'))
                                                     for o in cases[key]['occurrences']}),
                                gaps=list(gaps[key]) if gaps is not None else case_gaps(model, cases[key])))
                           for key in ids[start:start+size]])
    if matrix is not None:
        row, col, kind = matrix
        if min(row, col) < 0 or size > 50:
            raise ValueError('Invalid matrix window')
        operations = indexes.operations
        rows, columns = operations[row:row+size], operations[col:col+size]
        gap_index = _gap_index(model, cases, pairs, preview_digest)
        filtered_pairs = gap_index[2] if gaps_only else pairs
        assess = _case_assessments(model, cases, gap_index[0])
        cells = []
        for left in rows:
            for right in columns:
                a, b = (right, left) if kind in SYMMETRIC_KINDS and right < left else (left, right)
                keys = select(filtered_pairs.get((kind, a, b), ()))
                if keys:
                    cells.append(dict(left=left, right=right, count=len(keys), breakdown=_cell_breakdown(assess, keys),
                                      diagonal=left == right, directed=kind not in SYMMETRIC_KINDS))
        return dict(common, rows=rows, columns=columns, cells=cells, total=len(operations),
                    relationKinds=indexes.relation_kinds)
    if pair is not None:
        kind, left, right = pair
        if left not in data['operations'] or right not in data['operations']:
            raise KeyError('Unknown operation')
        if kind in SYMMETRIC_KINDS and right < left:
            left, right = right, left
        ids = pairs.get((kind, left, right), ())
        gaps = None
        if gaps_only:
            gaps, _, gap_pairs = _gap_index(model, cases, pairs, preview_digest)
            ids = gap_pairs.get((kind, left, right), ())
        ids = select(ids)
        return dict(common, total=len(ids), next=start+size if start+size < len(ids) else None,
                    cases=[with_state(dict(id=key, title=cases[key]['title'],
                                gaps=list(gaps[key]) if gaps is not None else case_gaps(model, cases[key]),
                                pairs=relation_pairs(cases[key], kind, left, right)))
                           for key in ids[start:start+size]])
    if case_id is None:
        gaps, ids = None, indexes.case_ids
        if gaps_only:
            gaps, ids, _ = _gap_index(model, cases, pairs, preview_digest)
        ids = select(ids)
        return dict(common, total=len(ids), next=start+size if start+size < len(ids) else None,
                    cases=[with_state(dict(id=c['id'], title=c['title'], crossDomain=_cross_domain(indexes[c['id']][0]),
                                gaps=list(gaps[c['id']]) if gaps is not None else case_gaps(model, c)))
                           for c in (cases[key] for key in ids[start:start+size])])
    if case_id not in cases:
        raise KeyError('Unknown interaction case')
    case = cases[case_id]
    (steps, step_positions, by_occurrence, observation_index, action_index, relation_index,
     resource_index, sequence, sequence_by_id, expectation_positions, resource_roots, distinct_neighbors) = indexes[case_id]
    window = steps[start:start+size]
    step_ids = {step['id'] for step in window}
    observation_ids = sorted(i for step in window for i in observation_index.get(step['id'], ()))
    action_ids = sorted(i for step in window for i in action_index.get(step['id'], ()))
    observations = [case['expectations'][i] for i in observation_ids]
    sequence_ids = sorted({i for e in observations for i in sequence_by_id.get(e['id'], ())})
    continuity = [sequence[i] for i in sequence_ids]
    visible_ids = {e['id'] for e in observations}
    related_observations = [case['expectations'][expectation_positions[key]]
                            for key in sorted({key for f in continuity for key in f['expectationIds']}
                                              - visible_ids)]
    def with_sampling_phase(occurrence):
        phases = data['operations'][occurrence['operationId']]['phases']
        phase = next((p.get('samplingPhase') for p in phases if p['id'] == occurrence['phaseId']), None)
        return dict(occurrence, samplingPhase=phase)

    occurrences = [with_sampling_phase(case['occurrences'][i]) for i in action_ids]
    relation_ids = {i for step in step_ids for i in relation_index.get(step, ())}
    relations = [case['relations'][i] for i in sorted(relation_ids)]
    endpoints = {r[k] for r in relations for k in ('from', 'to', 'fromEnd', 'toEnd') if k in r}
    related_occurrences = {key: dict(with_sampling_phase(by_occurrence[key]), stepIndex=step_positions[by_occurrence[key]['stepRef']],
                                     edge=steps[step_positions[by_occurrence[key]['stepRef']]]['edge'],
                                     domainRef=steps[step_positions[by_occurrence[key]['stepRef']]]['domainRef'])
                           for key in endpoints}
    labels = {label for occurrence in [*occurrences, *related_occurrences.values()]
              for label in occurrence_labels(occurrence)}
    resources = resource_relation_window(case['resourceRelations'], resource_index, labels)
    identities = {label: resource_roots[label] for label in sorted(labels) if label in resource_roots}
    visible_roots = set(identities.values())
    distinct_pairs = sorted((a, b) for a in visible_roots for b in distinct_neighbors.get(a, ())
                            if a < b and b in visible_roots)
    cross_domain = None
    if _cross_domain(steps):
        cross_domain = dict(domains=sorted({s['domainRef'] for s in steps}), expansion='cross_domain_unexpanded',
                            classification=classify_interaction_pairs(case, data['operations']))
    visible = dict(id=case['id'], title=case['title'], initial=case.get('initial', case.get('initialConditions', [])), steps=window,
                   occurrences=occurrences, expectations=observations, relations=relations,
                   relatedOccurrences=related_occurrences, resourceRelations=resources,
                   resourceIdentity=identities, distinctResourcePairs=distinct_pairs)
    visible['status'] = case_status(model, case)
    refs = {a for e in observations + related_observations for a in _expectation_basis(e)}
    refs.update(a for relation in relations for a in relation.get('sourceAnchorRefs', []))
    if case.get('kind') == 'InteractionCase':
        visible.update(initialConditions=case['initialConditions'], resourceBindings=case['resourceBindings'])
        refs.update(a for condition in case['initialConditions'] for a in condition['sourceAnchorRefs'])
    anchors = {}
    for key in refs:
        record = model.records.get(key)
        if record and record['kind'] == 'Anchor' and key in model.resolved and key in model.anchor_spans:
            anchors[key] = dict(artifact=record['artifact'], span=model.anchor_spans[key])
    diagnostic_anchors = anchors
    if case.get('kind') == 'InteractionCase':
        diagnostic_anchors = {key: value for key, value in anchors.items()
                              if model.records.get(value['artifact'], {}).get('artifactKind') == 'spec'}
    return dict(common, case=visible, crossDomain=cross_domain, anchors=anchors, relatedLinks=related_links(model, anchors),
                relatedPatterns=related_patterns(model, anchors),
                relatedEvidence=related_execution_evidence(model, anchors),
                diagnosticObservations=related_observations,
                opcDiagnostics=_case_opc(model, cases, data['operations'], preview_digest, case_id),
                opcNotDerived=list(OPC_NOT_DERIVED),
                diagnostics=interaction_diagnostics(observations, diagnostic_anchors) + continuity,
                totalSteps=len(steps), nextStep=start+size if start+size < len(steps) else None,
                behaviorVerified=False)


def _status_index(model):
    """Index immutable snapshot evidence once for all cases in a matrix."""
    by_kind = getattr(model, 'by_kind', {})
    reviews = getattr(model, 'reviews', {})
    runs = getattr(model, 'runs', {})
    key = (model.snapshot_id, model.profile, id(by_kind), id(reviews), id(runs),
           id(getattr(model, 'valid_traces', None)))
    with _status_cache_lock:
        cached = getattr(model, '_interaction_status_index', None)
        if cached and cached[0] == key:
            return cached[1]
        owners, links, results = defaultdict(set), defaultdict(list), defaultdict(list)
        patterns = {p['id']: p for p in by_kind.get('VerificationPattern', ())}
        for req in by_kind.get('Requirement', ()):
            if req.get('lifecycle') != 'deprecated':
                for anchor in req.get('sourceAnchors', ()):
                    owners[anchor].add(req['id'])
        valid = getattr(model, 'valid_traces', ()) or ()
        for trace in by_kind.get('Trace', ()):
            if (trace['relation'] != 'verified_by' or trace['to']['id'] not in patterns
                    or trace['id'] not in valid or model.profile not in trace['scope']
                    or trace.get('lifecycle') == 'deprecated'):
                continue
            links[trace['from']['id']].append((trace, reviews.get(trace['id'], {}).get('decision')))
        for run in by_kind.get('EvidenceRun', ()):
            if run.get('lifecycle') == 'deprecated' or run['profileId'] != model.profile or run['provenance'] == 'synthetic':
                continue
            grouped = defaultdict(list)
            for result in run['results']:
                grouped[(result['patternId'], result['checkpointId'])].append(result['status'])
            for pair, values in grouped.items():
                results[pair].append((runs.get(run['id']) == 'current',
                                      values[0] if len(values) == 1 else 'inconclusive'))
        index = owners, links, patterns, results
        model._interaction_status_index = key, index
        return index


def case_plan(model, case):
    """Resolve planning links independently of specification and execution state."""
    owners_by_anchor, links, patterns, results = _status_index(model)
    anchors = {a for e in case['expectations']
               for a in e.get('sourceAnchorRefs', e.get('expectation', {}).get('sourceAnchorRefs', ()))}
    owners = sorted({req for anchor in anchors for req in owners_by_anchor.get(anchor, ())})
    approved, candidate, required = set(), set(), set()
    for owner in owners:
        for trace, decision in links.get(owner, ()):
            pattern_id = trace['to']['id']
            if decision == 'approved':
                approved.add(pattern_id)
                checkpoint = trace['to'].get('fieldId')
                checkpoints = ([checkpoint] if checkpoint else [c['id'] for c in patterns[pattern_id].get('expected', ())])
                required.update((pattern_id, cp) for cp in checkpoints)
            elif decision != 'rejected':
                candidate.add(pattern_id)
    plan_state = ('no_requirement' if not owners else 'planned' if approved else
                  'planned_candidate' if candidate else 'unplanned')
    plan = dict(state=plan_state, requirementIds=owners, patternIds=sorted(approved),
                candidatePatternIds=sorted(candidate - approved))
    return plan, required, results


def case_status(model, case):
    """Keep specification, plan and checkpoint execution on independent axes."""
    gaps = case_gaps(model, case)
    groups = sorted({GAP_GROUPS[g] for g in gaps})
    specification = dict(state='gap' if gaps else 'stated', codes=gaps, groups=groups)
    plan, required, results = case_plan(model, case)
    if case.get('_localDraft'):
        return dict(specification=specification, plan=plan,
                    execution=dict(state='not_run', patternIds=[], stalePatternIds=[]), behaviorVerified=False)
    approved = set(plan['patternIds'])
    current, stale = {}, set()
    for pair in required:
        for is_current, status in results.get(pair, ()):
            if is_current:
                current.setdefault(pair, []).append(status)
            else:
                stale.add(pair)
    statuses = {s for values in current.values() for s in values}
    if not approved:
        execution_state = 'not_run'
    elif 'fail' in statuses:
        execution_state = 'fail'
    elif statuses == {'pass'} and required and set(current) == required and {p for p, _ in required} == approved:
        execution_state = 'pass'
    elif statuses - {'not_run'}:
        execution_state = 'partial' if 'pass' in statuses else 'inconclusive'
    elif stale:
        execution_state = 'stale'
    else:
        execution_state = 'not_run'
    execution = dict(state=execution_state, patternIds=sorted(approved),
                     stalePatternIds=sorted({p for p, _ in stale - set(current)}))
    return dict(specification=specification, plan=plan, execution=execution, behaviorVerified=False)
