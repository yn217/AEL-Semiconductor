"""Source-bound, versioned SEC-020 graph review and local exploration."""
import json
import sqlite3

import ai_task_planner as planner
import planner_workbench as wb
import reference_workbench as references
import semantic_graph as graph
from security_confidentiality import check_relative_path


def _prepare(root, scope, payload):
    if not isinstance(payload, dict) or not isinstance(payload.get('evidence'), list):
        raise ValueError('graph evidence required')
    allowed = {e.get('occurrenceId') for e in scope['entries']}
    identity = wb.readonly(check_relative_path(root, '.sael/coverage/identity.sqlite3'))
    evidence = {}
    try:
        for e in payload['evidence']:
            eid, oid, start, quote = (e.get(k) for k in ('id', 'occurrenceId', 'start', 'quote'))
            if not eid or eid in evidence or oid not in allowed or type(start) is not int or start < 0 or not isinstance(quote, str) or not quote:
                raise ValueError('invalid graph evidence')
            row = identity.execute('SELECT content_hash,text,locator FROM occurrences WHERE occurrence_id=?', (oid,)).fetchone()
            if not row or row[1] is None or row[1][start:start + len(quote)] != quote:
                raise ValueError('graph evidence differs from source')
            evidence[eid] = dict(e, contentHash=row[0], sourceLocator=json.loads(row[2]))
    finally:
        identity.close()
    nodes, edges = payload.get('nodes', []), payload.get('edges', [])
    if any(n.get('scopeId') != scope['coverageScopeId'] for n in nodes):
        raise ValueError('graph node scope mismatch')
    for edge in edges:
        if edge.get('reviewState', 'PROPOSED') != 'PROPOSED':
            raise ValueError('new edges must be proposed')
        if not edge.get('evidenceRefs') or any(ref not in evidence for ref in edge['evidenceRefs']):
            raise ValueError('edge evidence unavailable')
        if set(edge.get('sourceOccurrenceRefs', [])) != {evidence[r]['occurrenceId'] for r in edge['evidenceRefs']}:
            raise ValueError('edge source references differ from evidence')
    built = graph.build(nodes, edges)
    if built['errors']:
        raise ValueError('invalid graph: ' + planner.canonical(built['errors'][:5]))
    return dict(graph=built, evidence=evidence, binding=references.scope_binding(scope))


def action(root, scope, operation, actor, reason, payload):
    path = check_relative_path(root, '.sael/coverage/semantic-graph.sqlite3')
    for suffix in ('-wal', '-shm', '-journal'):
        check_relative_path(root, '.sael/coverage/semantic-graph.sqlite3' + suffix)
    binding = references.scope_binding(scope)
    if operation in ('graph-preview', 'graph-save'):
        spec = payload.get('graph') if operation == 'graph-save' else payload
        prepared = _prepare(root, scope, spec)
    elif operation not in ('graph-page', 'graph-explore', 'graph-review-preview', 'graph-review'):
        raise ValueError('unknown graph operation')
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS versions (binding TEXT, version INTEGER, digest TEXT, body TEXT, '
                   'actor TEXT, reason TEXT, PRIMARY KEY(binding,version))')
        db.executescript('''
            CREATE TABLE IF NOT EXISTS graph_edges(binding TEXT, version INTEGER, ordinal INTEGER, src TEXT, dst TEXT,
                body TEXT, PRIMARY KEY(binding,version,ordinal));
            CREATE INDEX IF NOT EXISTS graph_edges_src ON graph_edges(binding,version,src,ordinal);
            CREATE INDEX IF NOT EXISTS graph_edges_dst ON graph_edges(binding,version,dst,ordinal);
            CREATE TABLE IF NOT EXISTS graph_items(binding TEXT, version INTEGER, kind TEXT, id TEXT, body TEXT,
                PRIMARY KEY(binding,version,kind,id));
        ''')
        row = db.execute('SELECT version,digest FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1',
                         (binding,)).fetchone()
        version = row[0] if row else 0
        if operation in ('graph-preview', 'graph-save'):
            token = planner.digest([prepared, version, row[1] if row else None, actor, reason])
            if operation == 'graph-preview':
                return dict(previewDigest=token, version=version, nodes=len(prepared['graph']['nodes']),
                            edges=len(prepared['graph']['edges']))
            if payload.get('previewDigest') != token:
                raise ValueError('graph preview changed')
            updated = prepared
        else:
            if not row:
                raise ValueError('graph unavailable')
            if operation == 'graph-page':
                offset, limit = payload.get('offset', 0), payload.get('limit', 50)
                if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
                    raise ValueError('invalid page')
                where, args = 'binding=? AND version=?', [binding, version]
                if payload.get('nodeId'):
                    where += ' AND (src=? OR dst=?)'
                    args.extend([payload['nodeId'], payload['nodeId']])
                total = db.execute('SELECT COUNT(*) FROM graph_edges WHERE ' + where, args).fetchone()[0]
                page = [json.loads(r[0]) for r in db.execute('SELECT body FROM graph_edges WHERE ' + where +
                    ' ORDER BY ordinal LIMIT ? OFFSET ?', [*args, limit, offset])]
                ids = {n for e in page for n in (e['fromNodeId'], e['toNodeId'])}
                def item(kind, key):
                    return json.loads(db.execute('SELECT body FROM graph_items WHERE binding=? AND version=? '
                        'AND kind=? AND id=?', (binding, version, kind, key)).fetchone()[0])
                return dict(version=version, digest=row[1], total=total, edges=page,
                    nodes={n: item('node', n) for n in ids}, evidence={r: item('evidence', r)
                    for e in page for r in e['evidenceRefs']})
            body = db.execute('SELECT body FROM versions WHERE binding=? AND version=?', (binding, version)).fetchone()[0]
            current = json.loads(body)
            if planner.digest(current) != row[1]:
                raise ValueError('graph digest mismatch')
            g = current['graph']
            if operation == 'graph-explore':
                policy = payload.get('policy') or {}
                if any(type(policy.get(k, d)) is not int or not 1 <= policy.get(k, d) <= cap
                       for k, d, cap in (('maxFindings', 100, 1000), ('maxSteps', 100000, 1000000))):
                    raise ValueError('invalid exploration budget')
                obligations = graph.obligations(g, [scope['coverageScopeId']], str(version))
                result = graph.run_patterns(g, obligations, policy)
                return dict(version=version, digest=row[1], result=result,
                            rates=graph.rates(g, result['obligations'], [], []))
            if payload.get('expectedDigest') != row[1]:
                raise ValueError('graph changed')
            edge = next((e for e in g['edges'] if e['edgeId'] == payload.get('edgeId')), None)
            decision = payload.get('decision')
            if not edge or decision not in ('CONFIRMED', 'REJECTED', 'AMBIGUOUS'):
                raise ValueError('invalid graph review')
            if decision == 'CONFIRMED' and edge['origin'] not in ('EXPLICIT', 'DERIVED'):
                raise ValueError('inferred edge cannot be confirmed as specification')
            edge['reviewState'] = decision
            updated = current
            token = planner.digest([row[1], updated, actor, reason])
            if operation == 'graph-review-preview':
                return dict(previewDigest=token, edge=edge, version=version)
            if payload.get('previewDigest') != token:
                raise ValueError('graph review preview changed')
        db.execute('BEGIN IMMEDIATE')
        try:
            latest = db.execute('SELECT MAX(version) FROM versions WHERE binding=?', (binding,)).fetchone()[0] or 0
            if latest != version:
                raise ValueError('graph changed concurrently')
            digest = planner.digest(updated)
            db.execute('INSERT INTO versions VALUES (?,?,?,?,?,?)',
                       (binding, version + 1, digest, json.dumps(updated, ensure_ascii=False), actor, reason))
            for ordinal, edge in enumerate(updated['graph']['edges']):
                db.execute('INSERT INTO graph_edges VALUES (?,?,?,?,?,?)', (binding, version + 1, ordinal,
                    edge['fromNodeId'], edge['toNodeId'], json.dumps(edge, ensure_ascii=False)))
            for kind, items in (('node', updated['graph']['nodes']), ('evidence', updated['evidence'])):
                db.executemany('INSERT INTO graph_items VALUES (?,?,?,?,?)',
                    ((binding, version + 1, kind, key, json.dumps(value, ensure_ascii=False))
                     for key, value in items.items()))
            db.commit()
        except BaseException:
            db.rollback()
            raise
        return dict(version=version + 1, digest=digest)
    finally:
        db.close()
