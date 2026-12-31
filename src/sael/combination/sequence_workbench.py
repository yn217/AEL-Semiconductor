"""Source-bound SEC-022 sequence exploration and observation ledger."""
import json
import re
import sqlite3
import itertools
from collections import Counter

import ai_task_planner as planner
from combination_workbench import bound_evidence
import reference_workbench as references
import sequence_plan as plan
import sequence_exploration as exploration
from security_confidentiality import check_relative_path

GENERATOR = 'SEC022-bounded-2'


def validate_time_condition(condition, events):
    if not isinstance(condition, dict) or set(condition) - {'kind', 'offset', 'sameTransaction', 'sameSample'} or \
            not isinstance(condition.get('kind'), str) or condition['kind'] not in events or type(condition.get('offset')) is not int or \
            abs(condition['offset']) > 10**12 or any(
                k in condition and type(condition[k]) is not bool for k in ('sameTransaction', 'sameSample')) or \
            (condition.get('sameSample') and condition['offset'] != 0):
        raise ValueError('invalid temporal condition')


def prepare(root, scope, spec):
    if not isinstance(spec, dict):
        raise ValueError('invalid sequence specification')
    for key, limit in (('events', 256), ('observations', 256), ('rules', 2000), ('orderingConstraints', 64)):
        items = spec.get(key, [])
        if not isinstance(items, list) or len(items) > limit or any(not isinstance(item, dict) for item in items):
            raise ValueError('invalid sequence ' + key)
    evidence = bound_evidence(root, scope, spec.get('evidence', []))
    def refs(item):
        ids = item.get('evidenceRefs') or []
        if not isinstance(ids, list) or not ids or len(ids) > 256 or any(
                not isinstance(i, str) or i not in evidence for i in ids) or len(set(ids)) != len(ids):
            raise ValueError('source evidence required')
    events = {}
    for event in spec.get('events', []):
        eid = event.get('id')
        if not isinstance(eid, str) or not plan.ID.fullmatch(eid) or eid in events:
            raise ValueError('invalid event identity')
        if any(event.get(k) is not None and not isinstance(event[k], str)
               for k in ('clockDomain', 'edge', 'phase', 'resource', 'transactionId')):
            raise ValueError('invalid event context')
        if event.get('shape', 'UNKNOWN') not in ('PULSE', 'LEVEL', 'UNKNOWN') or \
                (event.get('shape') == 'PULSE' and (type(event.get('durationCycles')) is not int or
                 not 1 <= event['durationCycles'] <= 10**9)) or \
                (event.get('shape') == 'LEVEL' and event.get('value') is None):
            raise ValueError('invalid stimulus shape')
        refs(event)
        events[eid] = event
    if not events or len(events) > 256:
        raise ValueError('invalid event count')
    observations = {}
    for obs in spec.get('observations', []):
        oid = obs.get('id')
        if not isinstance(oid, str) or not plan.ID.fullmatch(oid) or oid in observations or obs.get('atKind') not in events or not obs.get('target'):
            raise ValueError('invalid observation')
        refs(obs)
        observations[oid] = obs
    rules = spec.get('rules', [])
    if len(observations) > 256 or len(rules) > 2000:
        raise ValueError('observation or rule budget exceeded')
    if any(n > 16 for n in Counter(o['atKind'] for o in observations.values()).values()) or \
            any(n > 64 for n in Counter(r.get('observationId') for r in rules).values()):
        raise ValueError('per-event observation or rule budget exceeded')
    rule_ids = set()
    for rule in rules:
        refs(rule)
        rid = rule.get('id')
        if not isinstance(rid, str) or not plan.ID.fullmatch(rid) or rid in rule_ids or \
                set(rule) - {'id', 'observationId', 'origin', 'value', 'evidenceRefs', 'when'} or \
                rule.get('observationId') not in observations or rule.get('origin') not in ('EXPLICIT', 'INFERRED') or rule.get('value') is None:
            raise ValueError('invalid observation rule')
        rule_ids.add(rid)
        conditions = rule.get('when', [])
        if not isinstance(conditions, list) or len(conditions) > 64:
            raise ValueError('invalid temporal conditions')
        for condition in conditions:
            validate_time_condition(condition, events)
    constraints = spec.get('orderingConstraints', [])
    if not isinstance(constraints, list) or len(constraints) > 64:
        raise ValueError('invalid ordering constraints')
    constraint_ids = set()
    for constraint in constraints:
        refs(constraint)
        cid = constraint.get('id')
        if not isinstance(cid, str) or not plan.ID.fullmatch(cid) or cid in constraint_ids or \
                constraint.get('firstKind') not in events or constraint.get('secondKind') not in events or \
                constraint.get('relation') not in ('BEFORE', 'SAME_CYCLE', 'AFTER') or \
                constraint.get('role') not in ('STIMULUS', 'RESPONSE') or constraint.get('origin') not in ('EXPLICIT', 'INFERRED') or \
                (constraint.get('firstKind') == constraint.get('secondKind') and constraint.get('pairing') != 'OCCURRENCE_ORDER') or \
                ('sameTransaction' in constraint and type(constraint['sameTransaction']) is not bool):
            raise ValueError('invalid ordering constraint')
        constraint_ids.add(cid)
    policy = spec.get('policy') or {}
    if not isinstance(policy, dict):
        raise ValueError('invalid sequence policy')
    refs(policy)
    initial_refs = policy.get('initialStateEvidenceRefs') or []
    if (policy.get('initialStateStatus') == 'EXPLICIT' and not initial_refs) or any(r not in evidence for r in initial_refs):
        raise ValueError('initial state requires source evidence')
    for transition in policy.get('transitions', []):
        refs(transition)
    generated = plan.Plan(events, policy)
    perspectives = exploration.perspective_ledger(spec.get('perspectives', []), evidence, generated.mode)
    return dict(events=events, observations=observations, rules=rules, orderingConstraints=constraints, policy=policy,
                evidence=evidence, perspectives=perspectives, binding=references.scope_binding(scope),
                count=None if generated.count is None else str(generated.count), frontier=generated.frontier)


def indexes(spec):
    by_kind, by_observation = {}, {}
    for obs in spec['observations'].values():
        by_kind.setdefault(obs['atKind'], []).append(obs)
    for rule in spec['rules']:
        if rule['origin'] in ('EXPLICIT', 'INFERRED'):
            by_observation.setdefault(rule['observationId'], []).append(rule)
    return by_kind, by_observation


def evaluate(sequence, spec, compiled=None):
    events, observations = sequence['events'], []
    by_kind, by_observation = compiled or indexes(spec)
    event_kinds = {}
    for e in events:
        event_kinds.setdefault(e['kind'], []).append(e)
    for index, event in enumerate(events):
        for obs in by_kind.get(event['kind'], []):
            matched, uncertain = [], []
            for rule in by_observation.get(obs['id'], []):
                state = 'TRUE'
                for cond in rule.get('when', []):
                    possible = event_kinds.get(cond['kind'], [])
                    definite, unknown = False, False
                    for other in possible:
                        if cond.get('sameTransaction') and other is not event:
                            a, b = event.get('transactionId'), other.get('transactionId')
                            if a is not None and b is not None and a != b:
                                continue
                            if a is None or b is None:
                                unknown = True
                                continue
                        if cond.get('sameSample') and other is not event:
                            a, b = event.get('edge'), other.get('edge')
                            c, d = event.get('phase'), other.get('phase')
                            if a is None or b is None or c is None or d is None:
                                unknown = True
                                continue
                            if a != b or c != d:
                                continue
                        if other is event and cond['offset'] == 0:
                            definite = True
                        elif event.get('clockDomain') and event['clockDomain'] == other.get('clockDomain') and \
                                event.get('cycle') is not None and other.get('cycle') is not None:
                            definite |= other['cycle'] - event['cycle'] == cond['offset']
                        else:
                            unknown = True
                    if not definite:
                        state = 'UNKNOWN' if unknown else 'FALSE'
                        if state == 'FALSE':
                            break
                if state == 'TRUE' and rule.get('origin') == 'INFERRED':
                    uncertain.append(rule)
                elif state == 'TRUE':
                    matched.append(rule)
                elif state == 'UNKNOWN':
                    uncertain.append(rule)
            values = {planner.canonical(r['value']) for r in matched}
            status = 'UNKNOWN' if uncertain else 'UNDEFINED_CANDIDATE' if not matched else \
                'CONFLICT_CANDIDATE' if len(values) > 1 else 'DEFINED'
            observations.append(dict(eventIndex=index, observationId=obs['id'], target=obs['target'],
                resource=obs.get('resource'), definitionState=status,
                expectedValue=matched[0]['value'] if status == 'DEFINED' else None,
                requirementRefs=[r.get('id') for r in matched], unresolvedRefs=[r.get('id') for r in uncertain],
                evidenceRefs=sorted({ref for r in matched + uncertain for ref in r['evidenceRefs']} | set(obs['evidenceRefs']))))
    checks, remaining_checks = [], 4096
    for constraint in spec.get('orderingConstraints', []):
        first = event_kinds.get(constraint['firstKind'], [])
        second = event_kinds.get(constraint['secondKind'], [])
        same_kind = constraint['firstKind'] == constraint['secondKind']
        total = len(first) * (len(first) - 1) // 2 if same_kind else len(first) * len(second)
        pairs = itertools.combinations(first, 2) if same_kind else itertools.product(first, second)
        unknown, violations, tested, relevant = 0, 0, 0, 0
        for a, b in itertools.islice(pairs, remaining_checks if constraint['origin'] == 'EXPLICIT' else 0):
            tested += 1
            if constraint.get('sameTransaction'):
                ta, tb = a.get('transactionId'), b.get('transactionId')
                if ta is None or tb is None:
                    unknown += 1
                    continue
                if ta != tb:
                    continue
            relevant += 1
            if not a.get('clockDomain') or a['clockDomain'] != b.get('clockDomain') or \
                    a.get('cycle') is None or b.get('cycle') is None:
                unknown += 1
                continue
            relation = 'BEFORE' if a['cycle'] < b['cycle'] else 'AFTER' if a['cycle'] > b['cycle'] else 'SAME_CYCLE'
            violations += relation != constraint['relation']
        remaining_checks -= tested
        missing_response = constraint['role'] == 'RESPONSE' and bool(first) != bool(second)
        missing_transactions = []
        if constraint['role'] == 'RESPONSE' and constraint.get('sameTransaction'):
            # A response for another transaction cannot discharge this obligation.
            first_ids = {e.get('transactionId') for e in first if e.get('transactionId') is not None}
            second_ids = {e.get('transactionId') for e in second if e.get('transactionId') is not None}
            missing_transactions = sorted(first_ids - second_ids)
            missing_response |= bool(missing_transactions)
            if any(e.get('transactionId') is None for e in first + second):
                unknown += 1
        status = 'VIOLATION_CANDIDATE' if violations else 'UNKNOWN' if unknown or tested < total or missing_response else \
            'NOT_APPLICABLE' if not relevant else 'SATISFIED_IN_STIMULUS'
        if constraint['origin'] != 'EXPLICIT':
            status = 'UNKNOWN'
        checks.append(dict(constraintId=constraint['id'], role=constraint['role'], status=status,
                           origin=constraint['origin'], evidenceRefs=constraint['evidenceRefs'], untestedPairs=total - tested,
                           missingResponseCandidate=missing_response, missingTransactionIds=missing_transactions,
                           violationKind=constraint['role'] + '_CONSTRAINT' if violations else None))
    return dict(sequence, observations=observations, orderingChecks=checks)


def action(root, scope, operation, actor, reason, payload):
    path = check_relative_path(root, '.sael/coverage/sequences.sqlite3')
    for suffix in ('-wal', '-shm', '-journal'):
        check_relative_path(root, '.sael/coverage/sequences.sqlite3' + suffix)
    binding = references.scope_binding(scope)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS specs(binding TEXT,digest TEXT,body TEXT,actor TEXT,reason TEXT,PRIMARY KEY(binding,digest));
            CREATE TABLE IF NOT EXISTS approvals(binding TEXT,digest TEXT,actor TEXT,reason TEXT,PRIMARY KEY(binding,digest));
            CREATE TABLE IF NOT EXISTS runs(binding TEXT,id TEXT,cursor TEXT,total TEXT,PRIMARY KEY(binding,id));
            CREATE TABLE IF NOT EXISTS rows(binding TEXT,run TEXT,ordinal TEXT,body TEXT,PRIMARY KEY(binding,run,ordinal));
            CREATE TABLE IF NOT EXISTS metrics(binding TEXT,run TEXT,state TEXT,count TEXT,PRIMARY KEY(binding,run,state));
            CREATE TABLE IF NOT EXISTS order_metrics(binding TEXT,run TEXT,state TEXT,count TEXT,PRIMARY KEY(binding,run,state));
            CREATE TABLE IF NOT EXISTS coverage_items(binding TEXT,run TEXT,kind TEXT,id TEXT,PRIMARY KEY(binding,run,kind,id));
        ''')
        if operation in ('sequence-preview', 'sequence-save'):
            spec = prepare(root, scope, payload.get('spec') if operation == 'sequence-save' else payload)
            digest = planner.digest(spec)
            token = planner.digest([binding, digest, actor, reason])
            if operation == 'sequence-preview':
                return dict(previewDigest=token, specDigest=digest, count=spec['count'], frontier=spec['frontier'],
                            perspectives=spec['perspectives'])
            if payload.get('previewDigest') != token:
                raise ValueError('sequence preview changed')
            db.execute('INSERT OR IGNORE INTO specs VALUES (?,?,?,?,?)', (binding, digest, json.dumps(spec), actor, reason))
            return dict(specDigest=digest)
        digest = payload.get('specDigest')
        row = db.execute('SELECT body,actor FROM specs WHERE binding=? AND digest=?', (binding, digest)).fetchone()
        if not row:
            raise ValueError('sequence specification unavailable')
        spec = json.loads(row[0])
        if planner.digest(spec) != digest:
            raise ValueError('sequence specification digest mismatch')
        if operation in ('sequence-approve-preview', 'sequence-approve'):
            if actor == row[1]:
                raise ValueError('independent reviewer required')
            token = planner.digest([binding, digest, actor, reason, 'APPROVE'])
            if operation == 'sequence-approve-preview':
                return dict(previewDigest=token, count=spec['count'], policy=spec['policy'],
                            events=list(spec['events']), observations=list(spec['observations']))
            if payload.get('previewDigest') != token:
                raise ValueError('sequence approval preview changed')
            db.execute('INSERT OR IGNORE INTO approvals VALUES (?,?,?,?)', (binding, digest, actor, reason))
            return dict(approved=True)
        if not db.execute('SELECT 1 FROM approvals WHERE binding=? AND digest=?', (binding, digest)).fetchone():
            raise ValueError('sequence approval required')
        if operation not in ('sequence-generate', 'sequence-page', 'sequence-detail'):
            raise ValueError('unknown sequence operation')
        generated = plan.Plan(spec['events'], spec['policy'])
        run = planner.digest([binding, digest, GENERATOR])
        if operation == 'sequence-page' and payload.get('progressOnly') is True:
            state = db.execute('SELECT cursor,total FROM runs WHERE binding=? AND id=?', (binding, run)).fetchone()
            return dict(runId=run, cursor=state[0] if state else '0', total=state[1] if state else None,
                        status='STARTED' if state else 'NOT_STARTED')
        if operation == 'sequence-generate':
            size = payload.get('size', 50)
            if type(size) is not int or not 1 <= size <= 500:
                raise ValueError('invalid sequence chunk size')
            per_kind = max(Counter(o['atKind'] for o in spec['observations'].values()).values(), default=1)
            size = min(size, max(1, 50000 // max(1, generated.max_events() * per_kind)))
            db.execute('BEGIN IMMEDIATE')
            try:
                db.execute('INSERT OR IGNORE INTO runs VALUES (?,?,?,?)', (binding, run, '0',
                    None if generated.count is None else str(generated.count)))
                cursor = int(db.execute('SELECT cursor FROM runs WHERE binding=? AND id=?', (binding, run)).fetchone()[0])
                expected = payload.get('expectedCursor')
                if expected is not None:
                    if not isinstance(expected, str) or not re.fullmatch(r'0|[1-9][0-9]{0,255}', expected):
                        raise ValueError('invalid sequence cursor')
                    if int(expected) != cursor:
                        raise ValueError('sequence cursor changed; reload the page before generating')
                end = min(generated.count, cursor + size) if generated.count is not None else 0
                compiled = indexes(spec)
                counts, order_counts = Counter(), Counter()
                for index in range(cursor, end):
                    result = evaluate(generated.at(index), spec, compiled)
                    counts.update(o['definitionState'] for o in result['observations'])
                    order_counts.update(c['role'] + ':' + c['status'] for c in result['orderingChecks'])
                    states = result.get('details', {}).get('states', [])
                    transitions = [e['transitionId'] for e in result['events'] if 'transitionId' in e]
                    coverage_items = [('state', s) for s in states] + [('transition', t) for t in transitions] + \
                        [('transitionPair', planner.canonical([a, b])) for a, b in zip(transitions, transitions[1:])]
                    db.executemany('INSERT OR IGNORE INTO coverage_items VALUES (?,?,?,?)',
                        ((binding, run, kind, key) for kind, key in coverage_items))
                    result['index'] = str(index)
                    result['sequenceId'] = 'SEQ-' + planner.digest([run, str(index)])[:24]
                    result['prefixDigests'] = plan.prefix_digests(result['events'], run)
                    db.execute('INSERT OR IGNORE INTO rows VALUES (?,?,?,?)', (binding, run, str(index), json.dumps(result)))
                for state_name, count in counts.items():
                    old = db.execute('SELECT count FROM metrics WHERE binding=? AND run=? AND state=?', (binding, run, state_name)).fetchone()
                    db.execute('INSERT OR REPLACE INTO metrics VALUES (?,?,?,?)',
                        (binding, run, state_name, str((int(old[0]) if old else 0) + count)))
                for state_name, count in order_counts.items():
                    old = db.execute('SELECT count FROM order_metrics WHERE binding=? AND run=? AND state=?',
                                     (binding, run, state_name)).fetchone()
                    db.execute('INSERT OR REPLACE INTO order_metrics VALUES (?,?,?,?)',
                        (binding, run, state_name, str((int(old[0]) if old else 0) + count)))
                db.execute('UPDATE runs SET cursor=? WHERE binding=? AND id=?', (str(end), binding, run))
                db.commit()
            except BaseException:
                db.rollback()
                raise
        state = db.execute('SELECT cursor,total FROM runs WHERE binding=? AND id=?', (binding, run)).fetchone()
        if not state:
            raise ValueError('sequence run unavailable')
        if operation == 'sequence-detail':
            index = payload.get('index')
            if not isinstance(index, str) or not index.isdecimal():
                raise ValueError('invalid sequence index')
            item = db.execute('SELECT body FROM rows WHERE binding=? AND run=? AND ordinal=?', (binding, run, index)).fetchone()
            if not item:
                raise ValueError('sequence unavailable')
            result = json.loads(item[0])
            event_index = payload.get('eventIndex', 0)
            if type(event_index) is not int or event_index < 0 or (
                    event_index >= len(result['events']) if result['events'] else event_index != 0):
                raise ValueError('invalid event index')
            result['observations'] = [o for o in result['observations'] if o['eventIndex'] == event_index]
            event_refs = list(spec['events'][result['events'][event_index]['kind']]['evidenceRefs']) if result['events'] else []
            if result['events'] and result['events'][event_index].get('transitionId'):
                tid = result['events'][event_index]['transitionId']
                transition = next(t for t in spec['policy']['transitions'] if t['id'] == tid)
                event_refs.extend(transition['evidenceRefs'])
            refs = {ref for o in result['observations'] for ref in o['evidenceRefs']} | set(event_refs) | \
                   {ref for c in result.get('orderingChecks', []) for ref in c['evidenceRefs']}
            return dict(sequence=result, eventEvidence={str(event_index): event_refs}, evidence={ref: spec['evidence'][ref] for ref in refs},
                        policyEvidence={ref: spec['evidence'][ref] for ref in spec['policy']['evidenceRefs'] +
                            (spec['policy'].get('initialStateEvidenceRefs') or [])})
        offset, limit = payload.get('offset', '0'), payload.get('limit', 20)
        if not isinstance(offset, str) or not offset.isdecimal() or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('invalid sequence page')
        start = int(offset)
        rows = []
        for i in range(start, min(start + limit, int(state[0]))):
            item = json.loads(db.execute('SELECT body FROM rows WHERE binding=? AND run=? AND ordinal=?',
                (binding, run, str(i))).fetchone()[0])
            rows.append(dict(index=item['index'], sequenceId=item['sequenceId'], eventCount=len(item['events']),
                observationCounts=dict(Counter(o['definitionState'] for o in item['observations'])),
                reachability=item['reachability'], reviewState=item['reviewState']))
        counts = dict(db.execute('SELECT state,count FROM metrics WHERE binding=? AND run=?', (binding, run)))
        order_counts = dict(db.execute('SELECT state,count FROM order_metrics WHERE binding=? AND run=?', (binding, run)))
        covered = dict(db.execute('SELECT kind,COUNT(*) FROM coverage_items WHERE binding=? AND run=? GROUP BY kind', (binding, run)))
        declared = None
        if generated.mode in ('STATE_PATH', 'TRANSITION_PAIR'):
            transitions = spec['policy']['transitions']
            starts = Counter(t['from'] for t in transitions)
            declared = dict(state=len(spec['policy']['states']), transition=len(transitions),
                            transitionPair=sum(starts[t['to']] for t in transitions))
        remaining = state[1] is not None and state[0] != state[1]
        frontier = ([dict(reason='BOUNDED_REMAINDER', nextCursor=state[0], total=state[1])]
                    if remaining else generated.frontier)
        perspectives = []
        for p in spec.get('perspectives', []):
            status = p['applicability']
            if status == 'APPLICABLE':
                status = ('UNBOUND' if not p.get('generationMode') else
                          'GENERATED_WITHIN_BOUND' if state[1] is not None and int(state[1]) > 0 and not remaining else
                          'PENDING')
            perspectives.append(dict(p, generationStatus=status))
        return dict(runId=run, cursor=state[0], total=state[1], rows=rows, mode=generated.mode,
                    observationCounts=counts, orderingCounts=order_counts,
                    perspectives=perspectives,
                    sequenceCoverage=dict(generated=state[0], expected=state[1]),
                    nextCursor=state[0] if remaining else None,
                    stateCoverage=dict(observed=covered, declared=declared, reachability='UNTESTED'),
                    status=('SYMBOLIC_FRONTIER' if generated.mode == 'SYMBOLIC' else 'UNRESOLVED_FRONTIER') if state[1] is None else
                        'EMPTY_PATH_SET' if generated.count == 0 else 'COMPLETE_WITHIN_BOUND' if state[0] == state[1] else 'RUNNING',
                    frontier=frontier, reachability='UNTESTED', generator=GENERATOR)
    finally:
        db.close()
