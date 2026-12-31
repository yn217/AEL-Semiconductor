"""SEC-021 source-bound finite-domain exploration with resumable SQLite chunks."""
import json
import copy
import re
import itertools
import math
from collections import Counter
import sqlite3

import ai_task_planner as planner
import condition_combination as cc
import reference_workbench as references
import semantic_graph_workbench as graph_workbench
import planner_workbench as wb
from security_confidentiality import check_relative_path

GENERATOR = 'SEC021-finite-2'

JS_SAFE_INTEGER = (1 << 53) - 1


def wire_numbers(value):
    """Preserve wide RTL integers across JSON/JavaScript boundaries."""
    if type(value) is int and abs(value) > JS_SAFE_INTEGER:
        return str(value)
    if isinstance(value, list):
        return [wire_numbers(v) for v in value]
    if isinstance(value, dict):
        return {k: wire_numbers(v) for k, v in value.items()}
    return value


def domain_integer(value):
    if type(value) is int:
        if abs(value) > JS_SAFE_INTEGER:
            raise ValueError('wide integers must be decimal strings')
        return value
    if isinstance(value, str) and len(value) <= 100 and re.fullmatch(r'-?(?:0|[1-9][0-9]*)', value):
        return int(value)
    raise ValueError('invalid decimal integer')


def normalize_guard_integers(guard, integer_ids):
    if not isinstance(guard, dict):
        return
    pair = guard.get('eq')
    if isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str) and pair[0] in integer_ids:
        pair[1] = domain_integer(pair[1])
    if 'not' in guard:
        normalize_guard_integers(guard['not'], integer_ids)
    for key in ('and', 'or'):
        if isinstance(guard.get(key), list):
            for child in guard[key]:
                normalize_guard_integers(child, integer_ids)


def ensure_output_index(db, binding, run):
    if db.execute('SELECT 1 FROM output_index_runs WHERE binding=? AND run=?', (binding, run)).fetchone():
        return
    db.execute('BEGIN IMMEDIATE')
    try:
        if not db.execute('SELECT 1 FROM output_index_runs WHERE binding=? AND run=?', (binding, run)).fetchone():
            counts = Counter()
            for ordinal, body in db.execute('SELECT ordinal,body FROM rows WHERE binding=? AND run=?', (binding, run)):
                row = json.loads(body)
                db.execute('INSERT OR IGNORE INTO row_states VALUES (?,?,?,?)', (binding, run, ordinal, row['rowState']))
                outputs = row.get('outputs', [])
                if row['rowState'] == 'NOT_APPLICABLE' or row.get('constraintUnknown'):
                    counts.update([('NOT_APPLICABLE' if row['rowState'] == 'NOT_APPLICABLE' else 'UNKNOWN')] * len(outputs))
                else:
                    counts.update(o['definitionState'] for o in outputs)
            db.executemany('INSERT OR REPLACE INTO output_counts VALUES (?,?,?,?)',
                ((binding, run, state, str(count)) for state, count in counts.items()))
            db.execute('INSERT INTO output_index_runs VALUES (?,?)', (binding, run))
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _guard(g, domains, depth=0):
    if not isinstance(g, dict) or len(g) != 1 or depth > 32:
        raise ValueError('invalid guard')
    key, value = next(iter(g.items()))
    if key == 'const' and type(value) is bool:
        return
    if key == 'var' and value in domains:
        return
    if key == 'eq' and isinstance(value, list) and len(value) == 2 and value[0] in domains and value[1] in domains[value[0]]:
        return
    if key == 'not':
        return _guard(value, domains, depth + 1)
    if key in ('and', 'or') and isinstance(value, list) and value:
        for item in value:
            _guard(item, domains, depth + 1)
        return
    raise ValueError('unknown guard variable or value')


def bound_evidence(root, scope, items):
    evidence = graph_workbench._prepare(root, scope, dict(nodes=[], edges=[], evidence=items))['evidence']
    identity = wb.readonly(check_relative_path(root, '.sael/coverage/identity.sqlite3'))
    try:
        docs = {(d['sourceId'], d.get('revisionId')): d for d in scope['documents']}
        for ev in evidence.values():
            row = identity.execute('SELECT document_id,revision_id FROM occurrences WHERE occurrence_id=?',
                                   (ev['occurrenceId'],)).fetchone()
            doc = docs.get(tuple(row)) if row else None
            if not doc:
                raise ValueError('evidence document revision unavailable')
            ev.update(artifactId=doc['sourceId'], revisionId=doc.get('revisionId'), sourceHash=doc.get('sha256'))
    finally:
        identity.close()
    return evidence


def prepare(root, scope, spec):
    if not isinstance(spec, dict):
        raise ValueError('invalid combination specification')
    spec = copy.deepcopy(spec)
    evidence = bound_evidence(root, scope, spec.get('evidence', []))
    domains, values, unknown, domain_context = spec.get('domains'), {}, [], {}
    if not isinstance(domains, list) or not 1 <= len(domains) <= 512:
        raise ValueError('invalid domains')
    for d in domains:
        did, kind = d.get('id'), d.get('type')
        if not isinstance(did, str) or not did or did in values or did in unknown or not d.get('evidenceRefs') or \
                any(ref not in evidence for ref in d['evidenceRefs']):
            raise ValueError('invalid or unbound domain')
        if kind == 'unknown':
            unknown.append(did)
        fields = ('hierarchy', 'width', 'signed', 'unit', 'clock', 'observation', 'assumptions')
        domain_context[did] = dict({k: d.get(k) for k in fields}, profileId=scope['profileId'],
            unspecified=[k for k in fields if d.get(k) is None])
        if kind == 'unknown':
            continue
        if kind == 'int' and (type(d.get('width')) is not int or not 1 <= d['width'] <= 256 or type(d.get('signed')) is not bool):
            raise ValueError('integer width and signedness required')
        if kind == 'int' and d.get('thresholds') and (not d.get('thresholdEvidenceRefs') or
                any(ref not in evidence for ref in d['thresholdEvidenceRefs'])):
            raise ValueError('numeric thresholds require source evidence')
        if kind == 'int':
            d['thresholds'] = [domain_integer(v) for v in d.get('thresholds', [])]
        v = cc.domain_values(d)
        if not v or len(v) > 4096 or any(type(x) not in (str, int, bool) for x in v) or \
                len({planner.canonical(x) for x in v}) != len(v):
            raise ValueError('invalid domain values')
        values[did] = v
    requirements, constraints = spec.get('requirements', []), spec.get('constraints', [])
    integer_ids = {d['id'] for d in domains if d['type'] == 'int'}
    for item in requirements + constraints:
        normalize_guard_integers(item.get('guard'), integer_ids)
    targets = spec.get('targets', [])
    if not isinstance(targets, list) or not targets or any(not isinstance(t, str) or not t for t in targets) or len(set(targets)) != len(targets):
        raise ValueError('invalid targets')
    policy = spec.get('generationPolicy') or dict(mode='EXHAUSTIVE')
    if not isinstance(policy, dict) or policy.get('mode') not in ('EXHAUSTIVE', 'BOUNDARY', 'PAIRWISE', 'T_WISE',
            'USER_SELECTED', 'RESOURCE_CONFLICT', 'CONDITION_PARTITION', 'SYMBOLIC'):
        raise ValueError('unsupported generation mode')
    mode = policy['mode']
    if mode in ('PAIRWISE', 'T_WISE'):
        strength = 2 if mode == 'PAIRWISE' else policy.get('strength')
        if type(strength) is not int or not 2 <= strength <= min(5, len(domains)) or type(policy.get('seed', 0)) is not int:
            raise ValueError('invalid covering policy')
    if mode == 'BOUNDARY' and not any(d['type'] == 'int' for d in domains):
        raise ValueError('boundary mode requires an integer domain')
    if mode in ('CONDITION_PARTITION', 'SYMBOLIC'):
        if len(domains) > 128 or any(d['type'] != 'bool' for d in domains) or len(requirements) + len(constraints) > 1000:
            raise ValueError('symbolic mode requires bounded Boolean domains and guards')
        for key, default, cap in (('maxStates', 20000, 50000), ('maxRegions', 5000, 5000)):
            if type(policy.get(key, default)) is not int or not 1 <= policy.get(key, default) <= cap:
                raise ValueError('invalid symbolic budget')
    if mode == 'USER_SELECTED':
        rows = policy.get('rows')
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    for key in integer_ids & row.keys():
                        row[key] = domain_integer(row[key])
        if not isinstance(rows, list) or not 1 <= len(rows) <= 5000 or unknown or any(
                not isinstance(r, dict) or set(r) != set(values) or any(r[k] not in values[k] for k in values) for r in rows):
            raise ValueError('invalid selected rows')
        if len({planner.canonical(r) for r in rows}) != len(rows):
            raise ValueError('duplicate selected row')
    if mode == 'RESOURCE_CONFLICT':
        groups = policy.get('groups')
        bools = {d['id'] for d in domains if d['type'] == 'bool'}
        if not isinstance(groups, list) or not 1 <= len(groups) <= 100 or unknown:
            raise ValueError('resource groups required')
        linked = graph_groups(root, scope, dict(resourceIds=[g.get('resourceId') for g in groups], limit=200))
        if policy.get('graphDigest') != linked['graphDigest']:
            raise ValueError('resource graph changed')
        graph_events = {g['resourceId']: set(g['events']) for g in linked['groups']}
        graph_evidence = {g['resourceId']: set(g['evidenceRefs']) for g in linked['groups']}
        seen = set()
        for group in groups:
            rid, ids, order = group.get('resourceId'), group.get('variableIds'), group.get('maxOrder')
            if not isinstance(rid, str) or not rid or rid in seen or not isinstance(ids, list) or not 1 <= len(ids) <= 64 or \
                    len(set(ids)) != len(ids) or set(ids) - bools or set(ids) - graph_events.get(rid, set()) or \
                    type(order) is not int or not 1 <= order <= len(ids) or \
                    not group.get('evidenceRefs') or any(ref not in evidence for ref in group['evidenceRefs']) or \
                    set(group['evidenceRefs']) - graph_evidence.get(rid, set()) or \
                    (group.get('targets') is not None and (not group['targets'] or set(group['targets']) - set(targets))):
                raise ValueError('invalid resource group')
            seen.add(rid)
    if len({r.get('id') for r in requirements}) != len(requirements):
        raise ValueError('duplicate requirement')
    for item in requirements + constraints:
        refs = item.get('evidenceRefs') or []
        if not refs or any(ref not in evidence for ref in refs) or item.get('origin') not in ('EXPLICIT', 'INFERRED'):
            raise ValueError('unbound requirement or constraint')
        if not unknown:
            _guard(item.get('guard'), values)
        if 'priority' in item and (type(item['priority']) is not int or not item.get('priorityEvidenceRefs') or
                any(ref not in evidence for ref in item['priorityEvidenceRefs'])):
            raise ValueError('priority requires source evidence')
    for r in requirements:
        if not r.get('id') or not isinstance(r.get('effects'), dict) or set(r['effects']) - set(targets) or \
                any(v is None for v in r['effects'].values()):
            raise ValueError('invalid requirement effects')
    return dict(domains=domains, domainContext=domain_context, requirements=requirements, constraints=constraints, targets=targets, generationPolicy=policy,
                evidence=evidence, unknownDomains=unknown, binding=references.scope_binding(scope))


def resource_set(policy):
    rows, contexts, frontier = [], [], []
    for group in policy['groups']:
        ids, order = group['variableIds'], group['maxOrder']
        count = sum(math.comb(len(ids), n) for n in range(order + 1))
        if len(rows) + count > 5000:
            raise ValueError('resource combination row budget exceeded')
        for n in range(order + 1):
            for active in itertools.combinations(ids, n):
                rows.append({i: int(i in active) for i in ids})
                contexts.append(group['resourceId'])
        remainder = (1 << len(ids)) - count
        if remainder:
            frontier.append(dict(resourceId=group['resourceId'], aboveOrder=order, remaining=str(remainder)))
    return dict(rows=rows, rowContexts=contexts, frontier=frontier, coverage='LOCAL_RESOURCE_SUBSETS')


def graph_groups(root, scope, payload):
    path = check_relative_path(root, '.sael/coverage/semantic-graph.sqlite3')
    if not path.is_file():
        raise ValueError('semantic graph unavailable')
    db = wb.readonly(path)
    binding = references.scope_binding(scope)
    try:
        row = db.execute('SELECT version FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1', (binding,)).fetchone()
        if not row:
            raise ValueError('semantic graph unavailable for scope')
        current, digest = graph_workbench.load_version(db, binding, row[0])
    finally:
        db.close()
    groups = {}
    for edge in current['graph']['edges']:
        if edge['reviewState'] != 'CONFIRMED' or edge.get('sourceStale') or edge['kind'] not in ('UPDATES', 'WRITES', 'SHARES_RESOURCE'):
            continue
        resource = current['graph']['nodes'][edge['toNodeId']]
        if resource['kind'] not in ('Resource', 'Register', 'BitField', 'Memory', 'State', 'Signal'):
            continue
        group = groups.setdefault(resource['id'], dict(resourceId=resource['id'], name=resource['name'], events=[], evidenceRefs=set()))
        group['events'].append(edge['fromNodeId'])
        group['evidenceRefs'].update(edge['evidenceRefs'])
    selected = payload.get('resourceIds')
    result = [dict(g, events=sorted(set(g['events'])), evidenceRefs=sorted(g['evidenceRefs']))
              for g in groups.values() if len(set(g['events'])) > 1 and (selected is None or g['resourceId'] in selected)]
    result.sort(key=lambda g: g['resourceId'])
    offset, limit = payload.get('offset', 0), payload.get('limit', 50)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError('invalid resource page')
    page = result[offset:offset + limit]
    refs = {ref for group in page for ref in group['evidenceRefs']}
    return dict(graphDigest=digest, total=len(result), groups=page,
                evidence={ref: current['evidence'][ref] for ref in refs}, domainReviewRequired=True)


def current_graph_digest(root, binding):
    path = check_relative_path(root, '.sael/coverage/semantic-graph.sqlite3')
    if not path.is_file():
        return None
    db = wb.readonly(path)
    try:
        row = db.execute('SELECT digest FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1', (binding,)).fetchone()
        return row[0] if row else None
    finally:
        db.close()


def action(root, scope, operation, actor, reason, payload):
    return wire_numbers(_action(root, scope, operation, actor, reason, payload))


def _action(root, scope, operation, actor, reason, payload):
    if operation == 'combination-graph-groups':
        return graph_groups(root, scope, payload)
    path = check_relative_path(root, '.sael/coverage/combinations.sqlite3')
    for suffix in ('-wal', '-shm', '-journal'):
        check_relative_path(root, '.sael/coverage/combinations.sqlite3' + suffix)
    binding = references.scope_binding(scope)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS specs(binding TEXT,digest TEXT,body TEXT,actor TEXT,reason TEXT,PRIMARY KEY(binding,digest));
            CREATE TABLE IF NOT EXISTS approvals(binding TEXT,digest TEXT,actor TEXT,reason TEXT,PRIMARY KEY(binding,digest));
            CREATE TABLE IF NOT EXISTS runs(binding TEXT,id TEXT,spec TEXT,cursor TEXT,total TEXT,status TEXT,PRIMARY KEY(binding,id));
            CREATE TABLE IF NOT EXISTS rows(binding TEXT,run TEXT,ordinal TEXT,body TEXT,PRIMARY KEY(binding,run,ordinal));
            CREATE TABLE IF NOT EXISTS metrics(binding TEXT,run TEXT,excluded TEXT,unknownConstraints TEXT,PRIMARY KEY(binding,run));
            CREATE TABLE IF NOT EXISTS generation_sets(binding TEXT,run TEXT,body TEXT,PRIMARY KEY(binding,run));
            CREATE TABLE IF NOT EXISTS row_states(binding TEXT,run TEXT,ordinal TEXT,state TEXT,PRIMARY KEY(binding,run,ordinal));
            CREATE INDEX IF NOT EXISTS row_states_filter ON row_states(binding,run,state,length(ordinal),ordinal);
            CREATE TABLE IF NOT EXISTS outputs(binding TEXT,run TEXT,ordinal TEXT,targetIndex INTEGER,body TEXT,
                PRIMARY KEY(binding,run,ordinal,targetIndex));
            CREATE TABLE IF NOT EXISTS output_counts(binding TEXT,run TEXT,state TEXT,count TEXT,PRIMARY KEY(binding,run,state));
            CREATE TABLE IF NOT EXISTS output_index_runs(binding TEXT,run TEXT,PRIMARY KEY(binding,run));
        ''')
        if operation in ('combination-preview', 'combination-save'):
            spec = prepare(root, scope, payload.get('spec') if operation == 'combination-save' else payload)
            digest = planner.digest(spec)
            token = planner.digest([digest, actor, reason])
            if operation == 'combination-preview':
                return dict(previewDigest=token, specDigest=digest, unknownDomains=spec['unknownDomains'])
            if payload.get('previewDigest') != token:
                raise ValueError('combination preview changed')
            db.execute('INSERT OR IGNORE INTO specs VALUES (?,?,?,?,?)', (binding, digest, json.dumps(spec), actor, reason))
            return dict(specDigest=digest)
        digest = payload.get('specDigest')
        row = db.execute('SELECT body,actor FROM specs WHERE binding=? AND digest=?', (binding, digest)).fetchone()
        if not row:
            raise ValueError('specification unavailable')
        spec = json.loads(row[0])
        if planner.digest(spec) != digest:
            raise ValueError('specification digest mismatch')
        if operation == 'combination-spec-page':
            section, offset, limit = payload.get('section', 'requirements'), payload.get('offset', 0), payload.get('limit', 50)
            if section not in ('domains', 'requirements', 'constraints', 'evidence') or type(offset) is not int or offset < 0 or \
                    type(limit) is not int or not 1 <= limit <= 200:
                raise ValueError('invalid specification page')
            items = list(spec[section].values()) if section == 'evidence' else spec[section]
            return dict(section=section, total=len(items), offset=offset, items=items[offset:offset + limit])
        if operation in ('combination-approve-preview', 'combination-approve'):
            if actor == row[1] or spec['unknownDomains']:
                raise ValueError('independent reviewer and known domains required')
            policy = spec['generationPolicy']
            if policy['mode'] == 'RESOURCE_CONFLICT' and current_graph_digest(root, binding) != policy['graphDigest']:
                raise ValueError('resource graph changed; specification requires review')
            token = planner.digest([binding, digest, actor, reason, 'APPROVE'])
            if operation == 'combination-approve-preview':
                return dict(previewDigest=token, specDigest=digest, targets=len(spec['targets']),
                    counts={k: len(spec[k]) for k in ('domains', 'requirements', 'constraints', 'evidence')},
                    generationMode=spec['generationPolicy']['mode'])
            if payload.get('previewDigest') != token:
                raise ValueError('approval preview changed')
            db.execute('INSERT OR IGNORE INTO approvals VALUES (?,?,?,?)', (binding, digest, actor, reason))
            return dict(specDigest=digest, approved=True)
        if not db.execute('SELECT 1 FROM approvals WHERE binding=? AND digest=?', (binding, digest)).fetchone():
            raise ValueError('approved specification required')
        if operation not in ('combination-generate', 'combination-page', 'combination-frontier-page', 'combination-frontier-resume'):
            raise ValueError('unknown combination operation')
        domains = spec['domains']
        target_indices = {target: i for i, target in enumerate(spec['targets'])}
        policy = spec['generationPolicy']
        mode = policy['mode']
        graph_current = mode != 'RESOURCE_CONFLICT' or current_graph_digest(root, binding) == policy['graphDigest']
        if operation in ('combination-generate', 'combination-frontier-resume') and not graph_current:
            raise ValueError('resource graph changed; specification requires review')
        full_product = cc.total_count(domains)
        run = planner.digest([binding, digest, GENERATOR, policy])
        ensure_output_index(db, binding, run)
        if operation == 'combination-page' and payload.get('progressOnly') is True:
            state = db.execute('SELECT cursor,total,status FROM runs WHERE binding=? AND id=?', (binding, run)).fetchone()
            return dict(runId=run, cursor=state[0] if state else '0', total=state[1] if state else None,
                        status=state[2] if state else 'NOT_STARTED')
        if operation == 'combination-frontier-resume':
            if mode not in ('CONDITION_PARTITION', 'SYMBOLIC'):
                raise ValueError('symbolic frontier required')
            db.execute('BEGIN IMMEDIATE')
            try:
                stored = db.execute('SELECT body FROM generation_sets WHERE binding=? AND run=?', (binding, run)).fetchone()
                if not stored:
                    raise ValueError('generate the initial regions first')
                selected = json.loads(stored[0])
                frontier = selected.get('frontier', [])
                index = payload.get('frontierIndex')
                if payload.get('frontierDigest') != planner.digest(frontier):
                    raise ValueError('symbolic frontier changed; reload before resuming')
                if type(index) is not int or not 0 <= index < len(frontier):
                    raise ValueError('invalid symbolic frontier index')
                old = frontier[index]
                resumed = cc.resume_symbolic_region(domains, old, selected['nodes'],
                    max_states=policy.get('maxStates', 20000), max_regions=policy.get('maxRegions', 5000))
                if resumed['nodes'] is not selected['nodes']:
                    nodes = selected['nodes']
                    base = len(nodes)
                    mapping = {key: str(base + i) for i, key in enumerate(resumed['nodes'])}
                    for key, node in resumed['nodes'].items():
                        node = dict(node)
                        if node['kind'] == 'node':
                            node['low'], node['high'] = mapping[node['low']], mapping[node['high']]
                        nodes[mapping[key]] = node
                    for item in resumed['frontier']:
                        item['nodeId'] = mapping[item['nodeId']]
                selected['rows'].extend(resumed['rows'])
                selected['rowContexts'].extend(resumed['rowContexts'])
                frontier[index:index+1] = resumed['frontier']
                if len(selected['rows']) > 50000 or len(selected['nodes']) > 50000:
                    raise ValueError('symbolic resume storage budget exceeded')
                db.execute('UPDATE generation_sets SET body=? WHERE binding=? AND run=?',
                           (json.dumps(selected), binding, run))
                cursor = int(db.execute('SELECT cursor FROM runs WHERE binding=? AND id=?', (binding, run)).fetchone()[0])
                status = ('RUNNING' if cursor < len(selected['rows']) else
                          'FRONTIER_REMAINS' if frontier else 'COMPLETE_GENERATION')
                db.execute('UPDATE runs SET total=?,status=? WHERE binding=? AND id=?',
                           (str(len(selected['rows'])), status, binding, run))
                db.commit()
            except BaseException:
                db.rollback()
                raise
        if operation == 'combination-generate':
            size = payload.get('size', 100)
            if type(size) is not int or not 1 <= size <= 1000:
                raise ValueError('invalid chunk size')
            size = min(size, max(1, 50000 // len(spec['targets'])))
            db.execute('BEGIN IMMEDIATE')
            try:
                selected = None
                if mode in ('PAIRWISE', 'T_WISE', 'USER_SELECTED', 'RESOURCE_CONFLICT', 'CONDITION_PARTITION', 'SYMBOLIC'):
                    cached = db.execute('SELECT body FROM generation_sets WHERE binding=? AND run=?', (binding, run)).fetchone()
                    if cached:
                        selected = json.loads(cached[0])
                    else:
                        if mode in ('CONDITION_PARTITION', 'SYMBOLIC'):
                            items = [r for r in spec['requirements'] + spec['constraints'] if r['origin'] == 'EXPLICIT']
                            selected = cc.symbolic_regions(domains, [r['guard'] for r in items],
                                policy.get('maxStates', 20000), policy.get('maxRegions', 5000))
                            selected['guardRefs'] = [r.get('id') or r['evidenceRefs'][0] for r in items]
                        else:
                            selected = (resource_set(policy) if mode == 'RESOURCE_CONFLICT' else
                            dict(rows=policy['rows'], coverage='USER_SELECTED') if mode == 'USER_SELECTED' else
                            cc.covering_array(domains, 2 if mode == 'PAIRWISE' else policy['strength'], policy.get('seed', 0)))
                        db.execute('INSERT INTO generation_sets VALUES (?,?,?)', (binding, run, json.dumps(selected)))
                total = len(selected['rows']) if selected else full_product
                db.execute('INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?,?)', (binding, run, digest, '0', str(total), 'RUNNING'))
                cursor = int(db.execute('SELECT cursor FROM runs WHERE binding=? AND id=?', (binding, run)).fetchone()[0])
                expected = payload.get('expectedCursor')
                if expected is not None:
                    if not isinstance(expected, str) or not re.fullmatch(r'0|[1-9][0-9]{0,255}', expected):
                        raise ValueError('invalid combination cursor')
                    if int(expected) != cursor:
                        raise ValueError('combination cursor changed; reload the page before generating')
                if selected:
                    end = min(total, cursor + size)
                    chunk = dict(rows=[dict(index=i, assignments=selected['rows'][i]) for i in range(cursor, end)],
                                 cursor=end, done=end == total)
                else:
                    chunk = cc.exhaustive_chunk(domains, cursor, size)
                reqs = [r for r in spec['requirements'] if r['origin'] == 'EXPLICIT']
                constraints = [dict(guard=c['guard'], evidenceRef=c['evidenceRefs'][0], resource=c.get('resource'))
                               for c in spec['constraints'] if c['origin'] == 'EXPLICIT']
                if mode == 'RESOURCE_CONFLICT':
                    groups = {g['resourceId']: g for g in policy['groups']}
                    evaluated = []
                    for row in chunk['rows']:
                        rid = selected['rowContexts'][row['index']]
                        local = [r for r in reqs if r.get('resource') == rid]
                        local_constraints = [c for c in constraints if c['resource'] in (None, rid)]
                        item = cc.evaluate_rows([row], local, groups[rid].get('targets', spec['targets']), local_constraints)[0]
                        item['constraintUnknown'] = [c['evidenceRef'] for c in local_constraints
                            if cc.evaluate(c['guard'], item['assignments']) == cc.UNKNOWN]
                        evaluated.append(item)
                else:
                    evaluated = cc.evaluate_rows(chunk['rows'], reqs, spec['targets'], constraints)
                output_counts = Counter()
                for item in evaluated:
                    if mode == 'RESOURCE_CONFLICT':
                        item['resourceId'] = selected['rowContexts'][item['index']]
                    if mode in ('CONDITION_PARTITION', 'SYMBOLIC'):
                        item['region'] = selected['rowContexts'][item['index']]
                        item['representativeOnly'] = True
                    if mode != 'RESOURCE_CONFLICT':
                        item['constraintUnknown'] = [c['evidenceRef'] for c in constraints
                            if cc.evaluate(c['guard'], item['assignments']) == cc.UNKNOWN]
                    if item['excludedBy']:
                        item['rowState'] = 'NOT_APPLICABLE'
                    elif item['constraintUnknown']:
                        item['rowState'] = 'UNKNOWN'
                    item['index'] = str(item['index'])
                    outputs = item.pop('outputs')
                    if item['rowState'] == 'NOT_APPLICABLE' or item['constraintUnknown']:
                        output_counts.update([('NOT_APPLICABLE' if item['rowState'] == 'NOT_APPLICABLE' else 'UNKNOWN')] * len(outputs))
                    else:
                        output_counts.update(o['definitionState'] for o in outputs)
                    db.execute('INSERT OR IGNORE INTO rows VALUES (?,?,?,?)', (binding, run, item['index'], json.dumps(item)))
                    db.executemany('INSERT OR IGNORE INTO outputs VALUES (?,?,?,?,?)',
                        ((binding, run, item['index'], target_indices[out['target']], json.dumps(out)) for out in outputs))
                    db.execute('INSERT OR IGNORE INTO row_states VALUES (?,?,?,?)', (binding, run, item['index'], item['rowState']))
                metrics = db.execute('SELECT excluded,unknownConstraints FROM metrics WHERE binding=? AND run=?', (binding, run)).fetchone()
                excluded, uncertain = (int(metrics[0]), int(metrics[1])) if metrics else (0, 0)
                excluded += sum(bool(r['excludedBy']) for r in evaluated)
                uncertain += sum(bool(r['constraintUnknown']) for r in evaluated)
                db.execute('INSERT OR REPLACE INTO metrics VALUES (?,?,?,?)', (binding, run, str(excluded), str(uncertain)))
                for state_name, increment in output_counts.items():
                    old = db.execute('SELECT count FROM output_counts WHERE binding=? AND run=? AND state=?',
                                     (binding, run, state_name)).fetchone()
                    db.execute('INSERT OR REPLACE INTO output_counts VALUES (?,?,?,?)',
                        (binding, run, state_name, str((int(old[0]) if old else 0) + increment)))
                all_excluded = 'CONSTRAINTS_INCONSISTENT' if mode == 'EXHAUSTIVE' and not any(
                    d['type'] == 'int' for d in domains) else 'ALL_GENERATED_ROWS_EXCLUDED'
                status = ('FRONTIER_REMAINS' if selected and selected.get('frontier') else
                          all_excluded if excluded == total else 'COMPLETE_GENERATION') if chunk['done'] else 'RUNNING'
                db.execute('UPDATE runs SET cursor=?,status=? WHERE binding=? AND id=?', (str(chunk['cursor']), status, binding, run))
                db.commit()
            except BaseException:
                db.rollback()
                raise
        state = db.execute('SELECT cursor,total,status FROM runs WHERE binding=? AND id=?', (binding, run)).fetchone()
        if not state:
            raise ValueError('generation unavailable')
        offset, limit = payload.get('offset', '0'), payload.get('limit', 50)
        if not isinstance(offset, str) or not offset.isdecimal() or type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError('invalid page')
        start = int(offset)
        target_offset, target_limit = payload.get('targetOffset', 0), payload.get('targetLimit', 32)
        if type(target_offset) is not int or not 0 <= target_offset < len(spec['targets']) or \
                type(target_limit) is not int or not 1 <= target_limit <= 100:
            raise ValueError('invalid target window')
        target_end = min(target_offset + target_limit, len(spec['targets']))
        selected_row = db.execute('SELECT body FROM generation_sets WHERE binding=? AND run=?', (binding, run)).fetchone()
        selected = json.loads(selected_row[0]) if selected_row else None
        if operation == 'combination-frontier-page':
            frontier = selected.get('frontier', []) if selected else []
            page = frontier[start:start + limit]
            nodes = selected.get('nodes', {}) if selected else {}
            return dict(total=len(frontier), frontier=page, frontierDigest=planner.digest(frontier),
                nodes={f['nodeId']: nodes[f['nodeId']]
                for f in page if 'nodeId' in f and f['nodeId'] in nodes})
        page = []
        row_filter = payload.get('state')
        allowed_states = ('DEFINED', 'PARTIALLY_DEFINED', 'UNDEFINED_CANDIDATE', 'OVERLAP_CANDIDATE',
                          'CONFLICT_CANDIDATE', 'UNKNOWN', 'NOT_APPLICABLE')
        if row_filter is not None and row_filter not in allowed_states:
            raise ValueError('invalid row state filter')
        if row_filter:
            count = db.execute('SELECT COUNT(*) FROM row_states WHERE binding=? AND run=? AND state=?',
                               (binding, run, row_filter)).fetchone()[0]
            indices = [int(r[0]) for r in db.execute('SELECT ordinal FROM row_states WHERE binding=? AND run=? AND state=? '
                'ORDER BY length(ordinal),ordinal LIMIT ? OFFSET ?', (binding, run, row_filter, limit, min(start, count)))]
        else:
            count = int(state[0])
            indices = range(start, min(start + limit, count))
        for index in indices:
            item = db.execute('SELECT body FROM rows WHERE binding=? AND run=? AND ordinal=?', (binding, run, str(index))).fetchone()
            if item:
                row = json.loads(item[0])
                if 'outputs' in row:
                    window = set(spec['targets'][target_offset:target_end])
                    row['outputs'] = [o for o in row['outputs'] if o['target'] in window]
                else:
                    row['outputs'] = [json.loads(r[0]) for r in db.execute('SELECT body FROM outputs WHERE binding=? AND run=? '
                        'AND ordinal=? AND targetIndex>=? AND targetIndex<? ORDER BY targetIndex',
                        (binding, run, str(index), target_offset, target_end))]
                page.append(row)
        metrics = db.execute('SELECT excluded,unknownConstraints FROM metrics WHERE binding=? AND run=?', (binding, run)).fetchone()
        output_counts = {state_name: count for state_name, count in db.execute(
            'SELECT state,count FROM output_counts WHERE binding=? AND run=?', (binding, run))}
        req_ids = {ref for item in page for out in item['outputs'] for ref in
                   out['matchedRequirementRefs'] + out['unresolvedReferences']}
        requirements = {r['id']: r for r in spec['requirements'] if r['id'] in req_ids}
        refs = {ref for r in requirements.values() for ref in r['evidenceRefs'] + (r.get('priorityEvidenceRefs') or [])} | \
               {ref for item in page for ref in item['excludedBy'] + item['constraintUnknown']}
        return dict(runId=run, cursor=state[0], total=state[1], status=state[2], rows=page, graphCurrent=graph_current,
                    filteredTotal=str(count), domains=[d['id'] for d in domains], targets=spec['targets'][target_offset:target_end],
                    targetOffset=target_offset, targetTotal=len(spec['targets']),
                    requirements=requirements, evidence={ref: spec['evidence'][ref] for ref in refs},
                    excluded=metrics[0] if metrics else '0', unknownConstraints=metrics[1] if metrics else '0',
                    outputDefinitionCounts=output_counts,
                    evaluatedOutputObligations=str(sum(int(v) for v in output_counts.values())),
                    ignoredInferredRequirements=sum(r['origin'] != 'EXPLICIT' for r in spec['requirements']),
                    mode=mode, fullProduct=str(full_product), generationPolicy=policy,
                    coverageBasis=selected['coverage'] if selected else ('BOUNDARY_REPRESENTATIVES' if
                        any(d['type'] == 'int' for d in domains) else 'FULL_FINITE_DOMAIN'),
                    rawObligations=selected.get('obligations') if selected else None,
                    frontier=selected.get('frontier', [])[:50] if selected else [],
                    frontierCount=len(selected.get('frontier', [])) if selected else 0,
                    expectedSetDigest=planner.digest([domains, policy, str(full_product), selected]),
                    generatedSetDigest=planner.digest(selected) if selected else None,
                    representativeDomains=[d['id'] for d in domains if d['type'] == 'int'],
                    generator=GENERATOR, reachability='UNTESTED')
    finally:
        db.close()
