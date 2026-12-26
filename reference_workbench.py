"""Build a source-bound reference inventory for a planner shard."""
import json
import re
import copy

import ai_task_planner as planner
import planner_workbench as wb
import reference_resolution as rr
from security_confidentiality import check_relative_path


def inventory(root, shard, scope=None):
    path = check_relative_path(root, '.sael/coverage/identity.sqlite3')
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, '.sael/coverage/identity.sqlite3' + suffix)
    db = wb.readonly(path)
    documents, missing, scanned = {}, [], []
    try:
        references = dict(shard['occurrenceRefs'])
        if scope is not None:
            references = {}
            for doc in scope['documents']:
                revisions = db.execute('SELECT manifest_digest FROM revisions WHERE document_id=? AND revision_id=? AND source_hash=?',
                    (doc['sourceId'], doc.get('revisionId'), doc.get('sha256'))).fetchall()
                if len(revisions) != 1:
                    missing.append('DOCUMENT:' + doc['sourceId'])
                    continue
                rows = db.execute('SELECT occurrence_id,kind,content_hash FROM occurrences WHERE document_id=? '
                    'AND revision_id=? AND manifest_digest=?', (doc['sourceId'], doc['revisionId'], revisions[0][0]))
                for oid, kind, digest in rows:
                    references[oid] = dict(status='available', digest=digest, documentId=doc['sourceId'],
                                           version=doc['revisionId'], elementType=kind)
            for entry in scope['entries']:
                if entry.get('processingRole') == 'PRIMARY' and entry.get('occurrenceId') not in references:
                    missing.append(entry.get('occurrenceId') or entry.get('entryId'))
        for oid, ref in references.items():
            if ref.get('status') != 'available':
                missing.append(oid)
                continue
            row = db.execute('SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?',
                             (oid, ref.get('digest'))).fetchone()
            if not row or row[0] is None:
                missing.append(oid)
                continue
            text = row[0]
            scanned.append(oid)
            kind = {'SECTION': 'section', 'TABLE': 'table', 'FIGURE': 'figure',
                    'FOOTNOTE': 'footnote'}.get(ref.get('elementType'))
            label_match = re.match(r'^\s*(?:表|図|脚注|第)?\s*(\d+(?:[.\-]\d+)*)', text)
            label = label_match.group(1) if label_match else None
            docid = ref.get('documentId')
            doc = documents.setdefault(docid, dict(revisionId=ref.get('version'), elements=[]))
            if doc['revisionId'] != ref.get('version'):
                raise ValueError('multiple revisions in source document')
            doc['elements'].append(dict(occurrenceId=oid, sourceId=docid, kind=kind, label=label,
                                        text=text, digest=ref['digest']))
    finally:
        db.close()
    index = rr.build_index(documents)
    edges, scan = [], []
    for docid, document in documents.items():
        for element in document['elements']:
            mentions = rr.extract_references(element)
            scan.append(dict(occurrenceId=element['occurrenceId'], result='MENTIONS_FOUND' if mentions else 'NONE_FOUND',
                             semanticReview='PENDING', sourceDigest=element['digest']))
            for position, mention in enumerate(mentions):
                resolved = rr.resolve(mention, docid, index)
                edge = rr.make_edge('REF-' + planner.digest([element['occurrenceId'], element['digest'], position, mention])[:24],
                    shard['plan']['scopeId'], element['occurrenceId'], mention, resolved)
                edge['sourceDigest'] = element['digest']
                edges.append(edge)
    return dict(edges=edges, scans=scan, missing=missing, coverage=rr.coverage(edges, source_scan_complete=False),
                note=('Document scope' if scope is not None else 'Shard scope') +
                     '. Semantic reference discovery remains pending.')


def action(root, shard, db, operation, actor, reason, payload):
    from origin_workbench import current_scope
    _, scope = current_scope(root, shard['plan']['snapshotId'], shard['plan']['profileId'], shard['plan']['scopeId'])
    result = inventory(root, shard, scope)
    digest = planner.digest(result)
    db.execute('CREATE TABLE IF NOT EXISTS reference_reviews '
               '(inventory_digest TEXT NOT NULL, edge_id TEXT NOT NULL, version INTEGER NOT NULL, body TEXT NOT NULL, '
               'actor TEXT NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(inventory_digest,edge_id,version))')
    latest = {}
    for edge_id, version, body in db.execute('SELECT edge_id,version,body FROM reference_reviews '
                                            'WHERE inventory_digest=? ORDER BY version', (digest,)):
        latest[edge_id] = (version, json.loads(body))
    result['edges'] = [latest.get(e['referenceId'], (0, e))[1] for e in result['edges']]
    result['coverage'] = rr.coverage(result['edges'], source_scan_complete=False)
    if operation == 'reference-preview':
        return dict(result, previewDigest=digest, versions={k: v[0] for k, v in latest.items()})
    if operation in ('reference-review-preview', 'reference-review'):
        if not isinstance(payload, dict) or payload.get('inventoryDigest') != digest:
            raise ValueError('reference inventory changed')
        edge = next((e for e in result['edges'] if e['referenceId'] == payload.get('edgeId')), None)
        if not edge:
            raise ValueError('reference unavailable')
        version = latest.get(edge['referenceId'], (0, None))[0]
        changes = payload.get('changes')
        allowed = {'resolutionState', 'semanticState', 'relationKind', 'applicabilityState', 'reviewState', 'targetCandidates'}
        if not isinstance(changes, dict) or set(changes) - allowed:
            raise ValueError('invalid review fields')
        if 'targetCandidates' in changes and (not isinstance(changes['targetCandidates'], list) or
                any(c not in edge['targetCandidates'] for c in changes['targetCandidates'])):
            raise ValueError('target must come from indexed candidates')
        if changes.get('resolutionState') == 'RESOLVED' and not changes.get('targetCandidates'):
            raise ValueError('select a candidate target')
        updated = rr.update_edge(copy.deepcopy(edge), {'id': actor, 'kind': 'HUMAN'}, **changes)
        updated['history'][-1]['reason'] = reason
        token = planner.digest([digest, version, updated, actor, reason])
        if operation == 'reference-review-preview':
            return dict(edge=updated, version=version, previewDigest=token)
        if payload.get('previewDigest') != token:
            raise ValueError('reference review preview changed')
        db.execute('BEGIN IMMEDIATE')
        try:
            current = db.execute('SELECT MAX(version) FROM reference_reviews WHERE inventory_digest=? AND edge_id=?',
                                 (digest, edge['referenceId'])).fetchone()[0] or 0
            if current != version:
                raise ValueError('reference was reviewed concurrently')
            db.execute('INSERT INTO reference_reviews VALUES (?,?,?,?,?,?)',
                       (digest, edge['referenceId'], version + 1, json.dumps(updated, ensure_ascii=False), actor, reason))
            db.commit()
        except BaseException:
            db.rollback()
            raise
        return dict(edge=updated, version=version + 1)
    if operation == 'reference-trace':
        start, max_depth = payload.get('occurrenceId'), payload.get('maxDepth', 4)
        if not isinstance(start, str) or type(max_depth) is not int or not 1 <= max_depth <= 20:
            raise ValueError('invalid trace parameters')
        by_source = {}
        for edge in result['edges']:
            by_source.setdefault(edge['sourceOccurrenceId'], []).append(edge)
        queue, visited, paths, frontier, cycles = [(start, 0, [start])], set(), [], [], []
        while queue:
            oid, depth, path = queue.pop(0)
            if oid in visited:
                continue
            visited.add(oid)
            for edge in by_source.get(oid, []):
                if edge['resolutionState'] != 'RESOLVED' or edge['reviewState'] != 'APPROVED':
                    frontier.append(dict(referenceId=edge['referenceId'], reason='UNREVIEWED_OR_UNRESOLVED'))
                    continue
                target = edge['targetCandidates'][0]['occurrenceId']
                paths.append(dict(referenceId=edge['referenceId'], path=path + [target]))
                if target in path:
                    cycles.append(path + [target])
                elif depth + 1 >= max_depth:
                    frontier.append(dict(referenceId=edge['referenceId'], occurrenceId=target, reason='DEPTH_LIMIT'))
                else:
                    queue.append((target, depth + 1, path + [target]))
        return dict(visited=sorted(visited), paths=paths, cycles=cycles, frontier=frontier)
    if operation != 'reference-save' or not isinstance(payload, dict) or payload.get('previewDigest') != digest:
        raise ValueError('current reference preview required')
    db.execute('CREATE TABLE IF NOT EXISTS reference_inventories '
               '(digest TEXT PRIMARY KEY, body TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL)')
    db.execute('INSERT OR IGNORE INTO reference_inventories VALUES (?,?,?,?)',
               (digest, json.dumps(result, ensure_ascii=False), actor, reason))
    return dict(digest=digest, edgeCount=len(result['edges']), missing=len(result['missing']))
