"""Source-bound, versioned SEC-020 graph review and local exploration."""
import json
import sqlite3

import ai_task_planner as planner
import planner_workbench as wb
import reference_workbench as references
import semantic_graph as graph
from security_confidentiality import check_relative_path

PATTERN_REVISION = 'SEC020-candidate-3'


def load_version(db, binding, version):
    """Materialize a verified version only for operations needing the whole graph."""
    base = db.execute('SELECT version,digest,body FROM versions WHERE binding=? AND version<=? '
        'AND body IS NOT NULL ORDER BY version DESC LIMIT 1', (binding, version)).fetchone()
    if not base:
        raise ValueError('graph version unavailable')
    current = json.loads(base[2])
    digest = planner.digest(current)
    if digest != base[1]:
        raise ValueError('graph digest mismatch')
    for number, stored, body in db.execute('SELECT v.version,v.digest,d.body FROM versions v JOIN graph_deltas d '
            'ON v.binding=d.binding AND v.version=d.version WHERE v.binding=? AND v.version>? AND v.version<=? '
            'ORDER BY v.version', (binding, base[0], version)):
        delta = json.loads(body)
        if planner.digest([digest, delta]) != stored:
            raise ValueError('graph delta digest mismatch')
        if delta['kind'] == 'edge-review':
            current['graph']['edges'][delta['ordinal']] = delta['edge']
            for oid in delta['clearScans']:
                current.setdefault('scanReviews', {}).pop(oid, None)
        else:
            current.setdefault('scanReviews', {})[delta['occurrenceId']] = delta['scan']
        digest = stored
    target = db.execute('SELECT digest FROM versions WHERE binding=? AND version=?', (binding, version)).fetchone()
    if not target or target[0] != digest:
        raise ValueError('graph version chain incomplete')
    return current, digest


def review_delta(db, root, scope, binding, version, digest, operation, payload, actor, reason):
    if payload.get('expectedDigest') != digest:
        raise ValueError('graph changed')
    base = db.execute('SELECT MAX(version) FROM versions WHERE binding=? AND version<=? AND body IS NOT NULL',
                      (binding, version)).fetchone()[0]
    if not db.execute('SELECT 1 FROM graph_edge_ids WHERE binding=? AND version=? LIMIT 1', (binding, base)).fetchone():
        # Older full versions predate the review indexes.
        current, _ = load_version(db, binding, base)
        with db:
            for ordinal, edge in enumerate(current['graph']['edges']):
                db.execute('INSERT OR IGNORE INTO graph_edge_ids VALUES (?,?,?,?)', (binding, base, edge['edgeId'], ordinal))
                db.executemany('INSERT OR IGNORE INTO graph_edge_sources VALUES (?,?,?,?)',
                    ((binding, base, oid, ordinal) for oid in edge['sourceOccurrenceRefs']))
    if operation in ('graph-scan-preview', 'graph-scan-review'):
        oid, state = payload.get('occurrenceId'), payload.get('state')
        if oid not in {e.get('occurrenceId') for e in scope['entries']} or state not in ('REVIEWED', 'NO_RELATION', 'PARTIAL'):
            raise ValueError('invalid source scan')
        identity = wb.readonly(check_relative_path(root, '.sael/coverage/identity.sqlite3'))
        try:
            source = identity.execute('SELECT content_hash,text,locator FROM occurrences WHERE occurrence_id=?', (oid,)).fetchone()
        finally:
            identity.close()
        if not source or source[1] is None:
            raise ValueError('source unavailable')
        linked = []
        for ordinal, in db.execute('SELECT ordinal FROM graph_edge_sources WHERE binding=? AND version=? AND occurrence=?',
                                    (binding, base, oid)):
            edge = edge_at(db, binding, base, version, ordinal)
            if edge['reviewState'] not in ('REJECTED', 'STALE') and not edge.get('sourceStale'):
                linked.append(edge['edgeId'])
        if (state == 'NO_RELATION' and linked) or (state == 'REVIEWED' and not linked):
            raise ValueError('source scan conflicts with graph edges')
        delta = dict(kind='scan-review', occurrenceId=oid,
                     scan=dict(state=state, contentHash=source[0], actor=actor, reason=reason))
        detail = dict(text=source[1], locator=json.loads(source[2]), edgeIds=linked)
    else:
        found = db.execute('SELECT ordinal FROM graph_edge_ids WHERE binding=? AND version=? AND edge_id=?',
                           (binding, base, payload.get('edgeId'))).fetchone()
        if not found or payload.get('decision') not in ('CONFIRMED', 'REJECTED', 'AMBIGUOUS'):
            raise ValueError('invalid graph review')
        edge = edge_at(db, binding, base, version, found[0])
        decision = payload['decision']
        if decision == 'CONFIRMED' and (edge['origin'] not in ('EXPLICIT', 'DERIVED') or
                edge['reviewState'] == 'STALE' or edge.get('sourceStale')):
            raise ValueError('unconfirmed or stale evidence cannot be confirmed')
        edge = dict(edge, reviewState=decision)
        delta = dict(kind='edge-review', ordinal=found[0], edge=edge, clearScans=edge['sourceOccurrenceRefs'])
        detail = dict(edge=edge)
    token = planner.digest([digest, delta, actor, reason])
    if operation in ('graph-review-preview', 'graph-scan-preview'):
        return dict(previewDigest=token, version=version, **detail)
    if payload.get('previewDigest') != token:
        raise ValueError('graph review preview changed')
    db.execute('BEGIN IMMEDIATE')
    try:
        latest = db.execute('SELECT version,digest FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1',
                            (binding,)).fetchone()
        if latest != (version, digest):
            raise ValueError('graph changed concurrently')
        new_digest = planner.digest([digest, delta])
        db.execute('INSERT INTO versions VALUES (?,?,?,?,?,?)', (binding, version + 1, new_digest, None, actor, reason))
        db.execute('INSERT INTO graph_deltas VALUES (?,?,?)', (binding, version + 1, json.dumps(delta, ensure_ascii=False)))
        if delta['kind'] == 'edge-review':
            edge = delta['edge']
            db.execute('INSERT INTO graph_edges VALUES (?,?,?,?,?,?)', (binding, version + 1, delta['ordinal'],
                edge['fromNodeId'], edge['toNodeId'], json.dumps(edge, ensure_ascii=False)))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return dict(version=version + 1, digest=new_digest)


def edge_at(db, binding, base, version, ordinal):
    row = db.execute('SELECT body FROM graph_edges WHERE binding=? AND ordinal=? AND version BETWEEN ? AND ? '
        'ORDER BY version DESC LIMIT 1', (binding, ordinal, base, version)).fetchone()
    if not row:
        raise ValueError('edge unavailable')
    return json.loads(row[0])


def exploration(db, binding, graph_digest, version, scope, payload, actor, reason, create, resume=False):
    policy = payload.get('policy') or {}
    if not isinstance(policy, dict) or set(policy) - {'maxFindings', 'maxSteps'} or any(
            type(policy.get(k, d)) is not int or not 1 <= policy.get(k, d) <= cap
            for k, d, cap in (('maxFindings', 100, 1000), ('maxSteps', 100000, 1000000))):
        raise ValueError('invalid exploration budget')
    policy = dict(maxFindings=policy.get('maxFindings', 100), maxSteps=policy.get('maxSteps', 100000))
    run_id = planner.digest([binding, graph_digest, PATTERN_REVISION, policy])
    db.executescript('''
        CREATE TABLE IF NOT EXISTS explorations(id TEXT PRIMARY KEY, summary TEXT, actor TEXT, reason TEXT);
        CREATE TABLE IF NOT EXISTS exploration_rows(id TEXT, kind TEXT, ordinal INTEGER, body TEXT,
            PRIMARY KEY(id,kind,ordinal));
    ''')
    parent, cursor = None, None
    if resume or (not create and payload.get('runId')):
        parent = payload.get('runId')
        previous = db.execute('SELECT summary FROM explorations WHERE id=?', (parent,)).fetchone()
        if not previous:
            raise ValueError('exploration unavailable')
        previous = json.loads(previous[0])
        if previous.get('graphDigest') != graph_digest or previous.get('patternRevision') != PATTERN_REVISION or \
                previous.get('binding', binding) != binding:
            raise ValueError('exploration is stale')
        if resume:
            cursor = previous.get('cursor')
            if not cursor:
                raise ValueError('exploration has no continuation')
            policy = previous['policy']
            run_id = planner.digest([parent, cursor, policy])
        else:
            run_id = parent
            parent = None
    row = db.execute('SELECT summary FROM explorations WHERE id=?', (run_id,)).fetchone()
    if not row and create:
        current, digest = load_version(db, binding, version)
        if digest != graph_digest:
            raise ValueError('graph digest mismatch')
        g = current['graph']
        result = graph.run_patterns(g, graph.obligations(g, [scope['coverageScopeId']], str(version)), policy, cursor)
        expected = {e.get('occurrenceId') for e in scope['entries'] if e.get('processingRole') == 'PRIMARY' and e.get('occurrenceId')}
        reviewed = {oid for oid, scan in current.get('scanReviews', {}).items() if scan['state'] in ('REVIEWED', 'NO_RELATION')}
        unparsed = sorted(expected - reviewed)
        rates = graph.rates(g, result['obligations'], expected, reviewed)
        rates.pop('unparsedSources')
        summary = dict(runId=run_id, binding=binding, graphDigest=graph_digest, patternRevision=PATTERN_REVISION, policy=policy,
            truncated=result['truncated'], complete=result['complete'], cursor=result['cursor'], parentRunId=parent,
            rates=rates, unparsedSourceCount=len(unparsed),
            counts={**{k: len(result[k]) for k in ('findings', 'obligations', 'frontier')}, 'unparsedSources': len(unparsed)})
        db.execute('BEGIN IMMEDIATE')
        try:
            inserted = db.execute('INSERT OR IGNORE INTO explorations VALUES (?,?,?,?)',
                (run_id, json.dumps(summary, ensure_ascii=False), actor, reason)).rowcount
            if inserted:
                for kind in ('findings', 'obligations', 'frontier'):
                    db.executemany('INSERT INTO exploration_rows VALUES (?,?,?,?)',
                        ((run_id, kind, i, json.dumps(item, ensure_ascii=False)) for i, item in enumerate(result[kind])))
                db.executemany('INSERT INTO exploration_rows VALUES (?,?,?,?)',
                    ((run_id, 'unparsedSources', i, json.dumps(item)) for i, item in enumerate(unparsed)))
            db.commit()
        except BaseException:
            db.rollback()
            raise
        row = db.execute('SELECT summary FROM explorations WHERE id=?', (run_id,)).fetchone()
    if not row:
        raise ValueError('exploration unavailable for current graph and policy')
    kind, offset, limit = payload.get('kind', 'findings'), payload.get('offset', 0), payload.get('limit', 50)
    if kind not in ('findings', 'obligations', 'frontier', 'unparsedSources') or type(offset) is not int or offset < 0 or \
            type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError('invalid exploration page')
    summary = json.loads(row[0])
    page = [json.loads(r[0]) for r in db.execute('SELECT body FROM exploration_rows WHERE id=? AND kind=? '
        'ORDER BY ordinal LIMIT ? OFFSET ?', (run_id, kind, limit, offset))]
    return dict(summary=summary, kind=kind, offset=offset, result={kind: page})


def _condition(value):
    if value is None:
        return None
    if isinstance(value, dict) and set(value) == {'symbol'} and isinstance(value['symbol'], str):
        return dict(op='ATOM', ref=value['symbol'])
    if isinstance(value, dict) and value.get('op') in ('and', 'or') and isinstance(value.get('args'), list):
        args = [_condition(v) for v in value['args']]
        if args and all(args):
            return dict(op=value['op'].upper(), args=args)
    if isinstance(value, dict) and value.get('op') == 'not':
        arg = _condition(value.get('arg'))
        if arg:
            return dict(op='NOT', args=[arg])
    raise ValueError('unsupported guard')


def from_drafts(drafts, scope, identity):
    """Produce proposed graph edges from bound atomic drafts; unknown hierarchy stays separate."""
    members = {e.get('occurrenceId') for e in scope['entries']}
    nodes, edges, evidence, unresolved = {}, [], {}, []
    kinds = dict(update='UPDATES', write='WRITES', read='READS', hold='HOLDS', reset='UPDATES')
    for draft in drafts:
        did = draft.get('draftId')
        if draft.get('currentReview', {}).get('state') in ('STALE', 'REJECTED'):
            unresolved.append(dict(draftId=did, reason='STALE_OR_REJECTED'))
            continue
        trigger = (draft.get('trigger') or {}).get('event')
        effect = draft.get('effect') or {}
        target, kind = effect.get('target'), kinds.get(effect.get('kind'))
        refs = []
        for ev in draft.get('sourceEvidence') or []:
            oid, quote = ev.get('occurrenceId'), ev.get('quote')
            row = identity.execute('SELECT text FROM occurrences WHERE occurrence_id=?', (oid,)).fetchone() if oid in members else None
            if not row or not isinstance(quote, str) or not quote or not row[0] or row[0].count(quote) != 1:
                continue
            start = row[0].index(quote)
            eid = 'EVID-' + planner.digest([oid, start, quote])[:24]
            evidence[eid] = dict(id=eid, occurrenceId=oid, start=start, quote=quote)
            refs.append(eid)
        if not all(isinstance(v, str) and v for v in (trigger, target, did)) or not kind or not refs:
            unresolved.append(dict(draftId=did, reason='UNSUPPORTED_OR_UNBOUND'))
            continue
        try:
            condition = _condition(draft.get('guard'))
        except ValueError:
            unresolved.append(dict(draftId=did, reason='GUARD_UNSUPPORTED'))
            continue
        domain = draft.get('scope') or {}
        path = domain.get('instancePath')
        # Without an explicit instance path, equal names across drafts cannot be merged.
        namespace = [domain, path if path else did]
        node_ids = []
        for name, node_kind in ((trigger, 'Event'), (target, 'Resource')):
            nid = 'NODE-' + planner.digest([scope['coverageScopeId'], namespace, node_kind, name])[:24]
            nodes[nid] = dict(id=nid, kind=node_kind, name=name, scopeId=scope['coverageScopeId'],
                path=[str(p) for p in path] if isinstance(path, list) else [str(path or did)],
                unknownReasons={f: 'not specified by atomic draft' for f in graph.UNKNOWN_FIELDS})
            node_ids.append(nid)
        edges.append(dict(edgeId='EDGE-' + planner.digest([did, node_ids, kind])[:24],
            fromNodeId=node_ids[0], toNodeId=node_ids[1], kind=kind, condition=condition,
            timing=draft.get('timing'), origin='EXPLICIT' if draft.get('classification') == 'EXPLICIT' else 'INFERRED',
            evidenceRefs=sorted(set(refs)), sourceOccurrenceRefs=sorted({evidence[r]['occurrenceId'] for r in refs}),
            reviewState='PROPOSED', draftId=did))
    return dict(nodes=list(nodes.values()), edges=edges, evidence=list(evidence.values())), unresolved


def atom_candidates(root, scope, run_id):
    from requirement_atom_store import Store
    from atomic_workbench import current_binding
    path = check_relative_path(root, '.sael/coverage/atoms.sqlite3')
    store = Store(path, readonly=True)
    identity = wb.readonly(check_relative_path(root, '.sael/coverage/identity.sqlite3'))
    try:
        review = store.review_run(run_id)
        if not current_binding(root, scope['snapshotId'], scope['profileId'], review) or \
                review['group'].get('coverageScopeId') != scope['coverageScopeId']:
            raise ValueError('atomic run binding changed')
        spec, unresolved = from_drafts(review['drafts'], scope, identity)
        return dict(graph=spec, unresolved=unresolved)
    finally:
        identity.close()
        store.db.close()


def rebase(root, scope, previous):
    """Retain old evidence and invalidate edges whose bound source no longer matches."""
    members = {e.get('occurrenceId') for e in scope['entries']}
    identity = wb.readonly(check_relative_path(root, '.sael/coverage/identity.sqlite3'))
    try:
        valid = set()
        for eid, ev in previous['evidence'].items():
            oid = ev['occurrenceId']
            row = identity.execute('SELECT content_hash,text FROM occurrences WHERE occurrence_id=?', (oid,)).fetchone() \
                if oid in members else None
            if row and row[0] == ev['contentHash'] and row[1] is not None and \
                    row[1][ev['start']:ev['start'] + len(ev['quote'])] == ev['quote']:
                valid.add(eid)
        edges = []
        for edge in previous['graph']['edges']:
            state = 'PROPOSED' if set(edge['evidenceRefs']) <= valid else 'STALE'
            edges.append(dict(edge, previousReviewState=edge['reviewState'], reviewState=state, sourceStale=state == 'STALE'))
        return dict(graph=dict(previous['graph'], edges=edges), evidence=previous['evidence'], scanReviews={},
                    binding=references.scope_binding(scope))
    finally:
        identity.close()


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
    return dict(graph=built, evidence=evidence, scanReviews={}, binding=references.scope_binding(scope))


def action(root, scope, operation, actor, reason, payload):
    if operation == 'graph-from-atoms':
        if not isinstance(payload.get('runId'), str) or not payload['runId']:
            raise ValueError('atomic run id required')
        return atom_candidates(root, scope, payload['runId'])
    path = check_relative_path(root, '.sael/coverage/semantic-graph.sqlite3')
    for suffix in ('-wal', '-shm', '-journal'):
        check_relative_path(root, '.sael/coverage/semantic-graph.sqlite3' + suffix)
    binding = references.scope_binding(scope)
    if operation in ('graph-preview', 'graph-save'):
        spec = payload.get('graph') if operation == 'graph-save' else payload
        prepared = _prepare(root, scope, spec)
    elif operation not in ('graph-page', 'graph-history', 'graph-bindings', 'graph-rebase-preview', 'graph-rebase',
                           'graph-explore', 'graph-explore-resume', 'graph-exploration-page', 'graph-scan-preview', 'graph-scan-review',
                           'graph-review-preview', 'graph-review'):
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
            CREATE INDEX IF NOT EXISTS graph_edges_ordinal ON graph_edges(binding,ordinal,version);
            CREATE TABLE IF NOT EXISTS graph_items(binding TEXT, version INTEGER, kind TEXT, id TEXT, body TEXT,
                PRIMARY KEY(binding,version,kind,id));
            CREATE TABLE IF NOT EXISTS graph_bindings(binding TEXT PRIMARY KEY, scope TEXT, snapshot TEXT, profile TEXT);
            CREATE TABLE IF NOT EXISTS graph_deltas(binding TEXT, version INTEGER, body TEXT, PRIMARY KEY(binding,version));
            CREATE TABLE IF NOT EXISTS graph_edge_ids(binding TEXT, version INTEGER, edge_id TEXT, ordinal INTEGER,
                PRIMARY KEY(binding,version,edge_id));
            CREATE TABLE IF NOT EXISTS graph_edge_sources(binding TEXT, version INTEGER, occurrence TEXT, ordinal INTEGER,
                PRIMARY KEY(binding,version,occurrence,ordinal));
        ''')
        row = db.execute('SELECT version,digest FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1',
                         (binding,)).fetchone()
        version = row[0] if row else 0
        if operation == 'graph-bindings':
            rows = db.execute('SELECT binding,snapshot FROM graph_bindings WHERE scope=? AND profile=? '
                'ORDER BY snapshot LIMIT 100', (scope['coverageScopeId'], scope['profileId'])).fetchall()
            return dict(bindings=[dict(binding=b, snapshot=s) for b, s in rows])
        if operation in ('graph-rebase-preview', 'graph-rebase'):
            source = payload.get('sourceBinding')
            authorized = db.execute('SELECT 1 FROM graph_bindings WHERE binding=? AND scope=? AND profile=?',
                (source, scope['coverageScopeId'], scope['profileId'])).fetchone()
            if not authorized or source == binding:
                raise ValueError('previous graph binding unavailable')
            old = db.execute('SELECT digest,version FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1',
                             (source,)).fetchone()
            previous, previous_digest = load_version(db, source, old[1])
            if previous_digest != old[0]:
                raise ValueError('previous graph digest mismatch')
            updated = rebase(root, scope, previous)
            token = planner.digest([source, old[0], updated, version, actor, reason])
            if operation == 'graph-rebase-preview':
                return dict(previewDigest=token, staleEdges=sum(e['reviewState'] == 'STALE' for e in updated['graph']['edges']))
            if payload.get('previewDigest') != token:
                raise ValueError('graph rebase preview changed')
        elif operation in ('graph-preview', 'graph-save'):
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
            if operation == 'graph-history':
                offset, limit = payload.get('offset', 0), payload.get('limit', 50)
                if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
                    raise ValueError('invalid history page')
                rows = db.execute('SELECT version,digest,actor,reason FROM versions WHERE binding=? '
                    'ORDER BY version DESC LIMIT ? OFFSET ?', (binding, limit, offset)).fetchall()
                return dict(total=version, versions=[dict(version=v, digest=d, actor=a, reason=r) for v, d, a, r in rows])
            if operation in ('graph-explore', 'graph-explore-resume', 'graph-exploration-page'):
                return exploration(db, binding, row[1], version, scope, payload, actor, reason,
                                   create=operation != 'graph-exploration-page', resume=operation == 'graph-explore-resume')
            if operation in ('graph-scan-preview', 'graph-scan-review', 'graph-review-preview', 'graph-review'):
                return review_delta(db, root, scope, binding, version, row[1], operation, payload, actor, reason)
            if operation == 'graph-page':
                latest_version = version
                requested = payload.get('version', version)
                if type(requested) is not int or not 1 <= requested <= version:
                    raise ValueError('invalid graph version')
                if requested != version:
                    historical = db.execute('SELECT digest FROM versions WHERE binding=? AND version=?',
                                            (binding, requested)).fetchone()
                    if not historical:
                        raise ValueError('graph version unavailable')
                    row = (requested, historical[0])
                    version = requested
                offset, limit = payload.get('offset', 0), payload.get('limit', 50)
                if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
                    raise ValueError('invalid page')
                base = db.execute('SELECT MAX(version) FROM versions WHERE binding=? AND version<=? AND body IS NOT NULL',
                                  (binding, version)).fetchone()[0]
                where = ('e.binding=? AND e.version BETWEEN ? AND ? AND NOT EXISTS '
                    '(SELECT 1 FROM graph_edges n WHERE n.binding=e.binding AND n.ordinal=e.ordinal '
                    'AND n.version>e.version AND n.version<=?)')
                args = [binding, base, version, version]
                if payload.get('nodeId'):
                    where += ' AND (e.src=? OR e.dst=?)'
                    args.extend([payload['nodeId'], payload['nodeId']])
                total = db.execute('SELECT COUNT(*) FROM graph_edges e WHERE ' + where, args).fetchone()[0]
                page = [json.loads(r[0]) for r in db.execute('SELECT e.body FROM graph_edges e WHERE ' + where +
                    ' ORDER BY e.ordinal LIMIT ? OFFSET ?', [*args, limit, offset])]
                ids = {n for e in page for n in (e['fromNodeId'], e['toNodeId'])}
                def item(kind, key):
                    return json.loads(db.execute('SELECT body FROM graph_items WHERE binding=? AND version=? '
                        'AND kind=? AND id=?', (binding, base, kind, key)).fetchone()[0])
                return dict(version=version, latestVersion=latest_version, digest=row[1], total=total, edges=page,
                    nodes={n: item('node', n) for n in ids}, evidence={r: item('evidence', r)
                    for e in page for r in e['evidenceRefs']})
            raise ValueError('unsupported graph operation')
        db.execute('BEGIN IMMEDIATE')
        try:
            latest = db.execute('SELECT MAX(version) FROM versions WHERE binding=?', (binding,)).fetchone()[0] or 0
            if latest != version:
                raise ValueError('graph changed concurrently')
            if operation == 'graph-rebase':
                latest_source = db.execute('SELECT digest FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1',
                                           (source,)).fetchone()
                if not latest_source or latest_source[0] != old[0]:
                    raise ValueError('source graph changed concurrently')
            digest = planner.digest(updated)
            db.execute('INSERT INTO versions VALUES (?,?,?,?,?,?)',
                       (binding, version + 1, digest, json.dumps(updated, ensure_ascii=False), actor, reason))
            db.execute('INSERT OR IGNORE INTO graph_bindings VALUES (?,?,?,?)',
                       (binding, scope['coverageScopeId'], scope['snapshotId'], scope['profileId']))
            for ordinal, edge in enumerate(updated['graph']['edges']):
                db.execute('INSERT INTO graph_edges VALUES (?,?,?,?,?,?)', (binding, version + 1, ordinal,
                    edge['fromNodeId'], edge['toNodeId'], json.dumps(edge, ensure_ascii=False)))
                db.execute('INSERT INTO graph_edge_ids VALUES (?,?,?,?)', (binding, version + 1, edge['edgeId'], ordinal))
                db.executemany('INSERT INTO graph_edge_sources VALUES (?,?,?,?)',
                    ((binding, version + 1, oid, ordinal) for oid in edge['sourceOccurrenceRefs']))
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
