"""SEC-021 source-bound finite-domain exploration with resumable SQLite chunks."""
import json
import sqlite3

import ai_task_planner as planner
import condition_combination as cc
import reference_workbench as references
import semantic_graph_workbench as graph_workbench
from security_confidentiality import check_relative_path

GENERATOR = 'SEC021-exhaustive-1'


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


def prepare(root, scope, spec):
    if not isinstance(spec, dict):
        raise ValueError('invalid combination specification')
    evidence = graph_workbench._prepare(root, scope, dict(nodes=[], edges=[], evidence=spec.get('evidence', [])))['evidence']
    domains, values, unknown = spec.get('domains'), {}, []
    if not isinstance(domains, list) or not 1 <= len(domains) <= 512:
        raise ValueError('invalid domains')
    for d in domains:
        did, kind = d.get('id'), d.get('type')
        if not isinstance(did, str) or not did or did in values or did in unknown or not d.get('evidenceRefs') or \
                any(ref not in evidence for ref in d['evidenceRefs']):
            raise ValueError('invalid or unbound domain')
        if kind == 'unknown':
            unknown.append(did)
            continue
        if kind == 'int' and (type(d.get('width')) is not int or not 1 <= d['width'] <= 256 or type(d.get('signed')) is not bool):
            raise ValueError('integer width and signedness required')
        v = cc.domain_values(d)
        if not v or len(v) > 4096 or any(type(x) not in (str, int, bool) for x in v) or \
                len({planner.canonical(x) for x in v}) != len(v):
            raise ValueError('invalid domain values')
        values[did] = v
    requirements, constraints = spec.get('requirements', []), spec.get('constraints', [])
    targets = spec.get('targets', [])
    if not isinstance(targets, list) or not targets or any(not isinstance(t, str) or not t for t in targets) or len(set(targets)) != len(targets):
        raise ValueError('invalid targets')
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
    return dict(domains=domains, requirements=requirements, constraints=constraints, targets=targets,
                evidence=evidence, unknownDomains=unknown, binding=references.scope_binding(scope))


def action(root, scope, operation, actor, reason, payload):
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
        if operation in ('combination-approve-preview', 'combination-approve'):
            if actor == row[1] or spec['unknownDomains']:
                raise ValueError('independent reviewer and known domains required')
            token = planner.digest([binding, digest, actor, reason, 'APPROVE'])
            if operation == 'combination-approve-preview':
                return dict(previewDigest=token, spec=spec)
            if payload.get('previewDigest') != token:
                raise ValueError('approval preview changed')
            db.execute('INSERT OR IGNORE INTO approvals VALUES (?,?,?,?)', (binding, digest, actor, reason))
            return dict(specDigest=digest, approved=True)
        if not db.execute('SELECT 1 FROM approvals WHERE binding=? AND digest=?', (binding, digest)).fetchone():
            raise ValueError('approved specification required')
        if operation not in ('combination-generate', 'combination-page'):
            raise ValueError('unknown combination operation')
        domains = spec['domains']
        total = cc.total_count(domains)
        run = planner.digest([binding, digest, GENERATOR, 'EXHAUSTIVE'])
        if operation == 'combination-generate':
            size = payload.get('size', 100)
            if type(size) is not int or not 1 <= size <= 1000:
                raise ValueError('invalid chunk size')
            db.execute('BEGIN IMMEDIATE')
            try:
                db.execute('INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?,?)', (binding, run, digest, '0', str(total), 'RUNNING'))
                cursor = int(db.execute('SELECT cursor FROM runs WHERE binding=? AND id=?', (binding, run)).fetchone()[0])
                chunk = cc.exhaustive_chunk(domains, cursor, size)
                reqs = [r for r in spec['requirements'] if r['origin'] == 'EXPLICIT']
                constraints = [dict(guard=c['guard'], evidenceRef=c['evidenceRefs'][0]) for c in spec['constraints'] if c['origin'] == 'EXPLICIT']
                evaluated = cc.evaluate_rows(chunk['rows'], reqs, spec['targets'], constraints)
                for item in evaluated:
                    item['constraintUnknown'] = [c['evidenceRef'] for c in constraints
                        if cc.evaluate(c['guard'], item['assignments']) == cc.UNKNOWN]
                    if item['excludedBy']:
                        item['rowState'] = 'NOT_APPLICABLE'
                    item['index'] = str(item['index'])
                    db.execute('INSERT OR IGNORE INTO rows VALUES (?,?,?,?)', (binding, run, item['index'], json.dumps(item)))
                metrics = db.execute('SELECT excluded,unknownConstraints FROM metrics WHERE binding=? AND run=?', (binding, run)).fetchone()
                excluded, uncertain = (int(metrics[0]), int(metrics[1])) if metrics else (0, 0)
                excluded += sum(bool(r['excludedBy']) for r in evaluated)
                uncertain += sum(bool(r['constraintUnknown']) for r in evaluated)
                db.execute('INSERT OR REPLACE INTO metrics VALUES (?,?,?,?)', (binding, run, str(excluded), str(uncertain)))
                status = ('CONSTRAINTS_INCONSISTENT' if excluded == total else 'COMPLETE_GENERATION') if chunk['done'] else 'RUNNING'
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
        page = []
        for index in range(start, min(start + limit, int(state[0]))):
            item = db.execute('SELECT body FROM rows WHERE binding=? AND run=? AND ordinal=?', (binding, run, str(index))).fetchone()
            if item:
                page.append(json.loads(item[0]))
        metrics = db.execute('SELECT excluded,unknownConstraints FROM metrics WHERE binding=? AND run=?', (binding, run)).fetchone()
        return dict(runId=run, cursor=state[0], total=state[1], status=state[2], rows=page,
                    excluded=metrics[0] if metrics else '0', unknownConstraints=metrics[1] if metrics else '0',
                    ignoredInferredRequirements=sum(r['origin'] != 'EXPLICIT' for r in spec['requirements']),
                    mode='EXHAUSTIVE', representativeDomains=[d['id'] for d in domains if d['type'] == 'int'],
                    generator=GENERATOR, reachability='UNTESTED')
    finally:
        db.close()
