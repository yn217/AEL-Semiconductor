"""Build a source-bound reference inventory for a planner shard."""
import json
import re
import copy
import sqlite3

import ai_task_planner as planner
import planner_workbench as wb
import reference_resolution as rr
from security_confidentiality import check_relative_path


def scope_binding(scope):
    return planner.digest([scope['coverageScopeId'], scope['snapshotId'], scope['profileId'], scope['generation'],
        sorted((d['sourceId'], d.get('revisionId') or '', d.get('sha256') or '') for d in scope['documents'])])


def candidate_sections(documents):
    """Index possible targets for implicit references without approving them."""
    terms = {'REF-011': re.compile(r'reset|リセット', re.I),
             'REF-012': re.compile(r'clock|クロック', re.I),
             'REF-010': re.compile(r'共通仕様|共通制約|common\s+(?:spec|constraint)', re.I)}
    index = {kind: [] for kind in terms}
    for docid, document in documents.items():
        for element in document['elements']:
            if element['kind'] != 'section':
                continue
            for kind, pattern in terms.items():
                if pattern.search(element['text']):
                    index[kind].append(dict(documentId=docid, revisionId=document['revisionId'],
                        sourceId=element['sourceId'], occurrenceId=element['occurrenceId'], scope=None))
    return index


def implicit_candidates(mention, source_id, occurrence_id, index, limit=100):
    candidates = [c for c in index.get(mention['referenceKind'], []) if c['occurrenceId'] != occurrence_id]
    candidates.sort(key=lambda c: (c['documentId'] != source_id, c['documentId'], c['occurrenceId']))
    return dict(targetCandidates=candidates[:limit],
                resolutionState='SEARCH_INCOMPLETE' if len(candidates) > limit else 'PENDING',
                availabilityState='AVAILABLE', reason='implicit targets require review')


def apply_publication(path, scope, metadata):
    """Attach published normative context; stale publications cannot authorize context."""
    if not path.is_file():
        return []
    db = wb.readonly(path)
    try:
        row = db.execute('SELECT digest,body FROM publications WHERE scope=? AND snapshot=? AND profile=?',
            (scope['coverageScopeId'], scope['snapshotId'], scope['profileId'])).fetchone()
    finally:
        db.close()
    if not row:
        return []
    publication = json.loads(row[1])
    if planner.digest(publication) != row[0] or publication.get('scopeBinding') != scope_binding(scope):
        return [dict(code='REFERENCE_PUBLICATION_STALE')]
    diagnostics = []
    for edge in publication['edges']:
        source = metadata.get(edge['sourceOccurrenceId'])
        if not source or source['digest'] != edge.get('sourceDigest') or source['version'] != edge.get('sourceRevisionId'):
            diagnostics.append(dict(code='REFERENCE_SOURCE_STALE', referenceId=edge['referenceId']))
            continue
        approved = edge['reviewState'] == 'APPROVED'
        if approved and (edge['applicabilityState'] == 'FALSE' or edge['relationKind'] in
                         ('ILLUSTRATES', 'INFORMATIVE_REFERENCE', 'ALIAS_OF')):
            continue
        normative = approved and edge['semanticState'] == 'CONFIRMED' and edge['applicabilityState'] == 'TRUE' and \
            edge['relationKind'] in ('DEFINES', 'CONSTRAINS', 'EXCEPTION_TO', 'OVERRIDES', 'DEPENDS_ON', 'NORMATIVE_REFERENCE')
        if edge['reviewState'] == 'REJECTED' or (edge['origin'] == 'CANDIDATE' and not approved):
            continue
        target = edge['targetCandidates'][0] if normative and edge['resolutionState'] == 'RESOLVED' else None
        target_id = target and target['occurrenceId']
        target_meta = metadata.get(target_id) if target_id else None
        if not target_meta or target_meta['version'] != target['revisionId'] or target_meta['documentId'] != target['documentId']:
            target_id = 'missing-reference:' + edge['referenceId']
            diagnostics.append(dict(code='REFERENCE_CONTEXT_UNRESOLVED', referenceId=edge['referenceId']))
        source['requires'].append(dict(occurrenceId=target_id, reason='REFERENCE_CONTEXT', required=True,
                                       referenceId=edge['referenceId']))
    return diagnostics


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
    implicit_index = candidate_sections(documents)
    edges, scan = [], []
    for docid, document in documents.items():
        for element in document['elements']:
            mentions = rr.extract_references(element)
            scan.append(dict(occurrenceId=element['occurrenceId'], result='MENTIONS_FOUND' if mentions else 'NONE_FOUND',
                             semanticReview='PENDING', sourceDigest=element['digest']))
            for position, mention in enumerate(mentions):
                resolved = rr.resolve(mention, docid, index)
                if mention['origin'] == 'CANDIDATE':
                    resolved = implicit_candidates(mention, docid, element['occurrenceId'], implicit_index)
                edge = rr.make_edge('REF-' + planner.digest([element['occurrenceId'], element['digest'], position, mention])[:24],
                    shard['plan']['scopeId'], element['occurrenceId'], mention, resolved)
                edge['sourceDigest'] = element['digest']
                edge['sourceRevisionId'] = document['revisionId']
                edge['mentionSpan'] = dict(start=mention['start'], end=mention['end'])
                evidence = 'EVID-' + planner.digest([element['occurrenceId'], element['digest'],
                                                    mention['start'], mention['end']])[:24]
                edge['evidenceRefs'] = [evidence]
                edge['sourceEvidence'] = dict(evidenceId=evidence, occurrenceId=element['occurrenceId'],
                    revisionId=document['revisionId'], contentHash=element['digest'],
                    **edge['mentionSpan'], quote=mention['mention'])
                edges.append(edge)
    return dict(edges=edges, scans=scan, missing=missing, coverage=rr.coverage(edges, source_scan_complete=False),
                note=('Document scope' if scope is not None else 'Shard scope') +
                     '. Semantic reference discovery remains pending.')


def action(root, shard, db, operation, actor, reason, payload):
    from origin_workbench import current_scope
    _, scope = current_scope(root, shard['plan']['snapshotId'], shard['plan']['profileId'], shard['plan']['scopeId'])
    result = dict(inventory(root, shard, scope))
    digest = planner.digest(result)
    db.execute('CREATE TABLE IF NOT EXISTS reference_reviews '
               '(inventory_digest TEXT NOT NULL, edge_id TEXT NOT NULL, version INTEGER NOT NULL, body TEXT NOT NULL, '
               'actor TEXT NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(inventory_digest,edge_id,version))')
    latest = {}
    for edge_id, version, body in db.execute('SELECT edge_id,version,body FROM reference_reviews '
                                            'WHERE inventory_digest=? ORDER BY version', (digest,)):
        latest[edge_id] = (version, json.loads(body))
    result['edges'] = [dict(latest.get(e['referenceId'], (0, e))[1], indexedCandidates=e['targetCandidates'])
                       for e in result['edges']]
    result['coverage'] = rr.coverage(result['edges'], source_scan_complete=False)
    if operation == 'reference-preview':
        return dict(result, previewDigest=digest, versions={k: v[0] for k, v in latest.items()})
    if operation == 'reference-detail':
        edge = next((e for e in result['edges'] if e['referenceId'] == payload.get('edgeId')), None)
        if not edge:
            raise ValueError('reference unavailable')
        path = check_relative_path(root, '.sael/coverage/identity.sqlite3')
        for suffix in ('-wal', '-shm'):
            check_relative_path(root, '.sael/coverage/identity.sqlite3' + suffix)
        identity = wb.readonly(path)
        try:
            def source_text(oid, revision, doc):
                row = identity.execute('SELECT text,content_hash FROM occurrences WHERE occurrence_id=? '
                    'AND revision_id=? AND document_id=?', (oid, revision, doc)).fetchone()
                return dict(occurrenceId=oid, revisionId=revision, documentId=doc,
                            text=row[0] if row else None, digest=row[1] if row else None)
            row = identity.execute('SELECT document_id FROM occurrences WHERE occurrence_id=? '
                'AND revision_id=? AND content_hash=?', (edge['sourceOccurrenceId'], edge['sourceRevisionId'],
                                                         edge['sourceDigest'])).fetchone()
            source = source_text(edge['sourceOccurrenceId'], edge['sourceRevisionId'], row[0] if row else None)
            targets = [source_text(c['occurrenceId'], c['revisionId'], c['documentId'])
                       for c in edge.get('indexedCandidates', [])]
            return dict(edge=edge, source=source, targets=targets, inventoryDigest=digest)
        finally:
            identity.close()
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
                any(c not in edge['indexedCandidates'] for c in changes['targetCandidates'])):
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
        return rr.trace_reviewed(result['edges'], payload.get('occurrenceId'),
                                 payload.get('maxDepth', 4), payload.get('maxEdges', 10000))
    if operation != 'reference-save' or not isinstance(payload, dict) or payload.get('previewDigest') != digest:
        raise ValueError('current reference preview required')
    db.execute('CREATE TABLE IF NOT EXISTS reference_inventories '
               '(digest TEXT PRIMARY KEY, body TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL)')
    db.execute('INSERT OR IGNORE INTO reference_inventories VALUES (?,?,?,?)',
               (digest, json.dumps(result, ensure_ascii=False), actor, reason))
    # Publish the reviewed snapshot for subsequent planning across shards.
    path = check_relative_path(root, '.sael/coverage/references.sqlite3')
    for suffix in ('-wal', '-shm', '-journal'):
        check_relative_path(root, '.sael/coverage/references.sqlite3' + suffix)
    result['scopeBinding'] = scope_binding(scope)
    publication = sqlite3.connect(path, timeout=30)
    try:
        publication.execute('CREATE TABLE IF NOT EXISTS publications '
            '(scope TEXT, snapshot TEXT, profile TEXT, digest TEXT NOT NULL, body TEXT NOT NULL, '
            'actor TEXT NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(scope,snapshot,profile))')
        body = json.dumps(result, ensure_ascii=False)
        publication.execute('INSERT OR REPLACE INTO publications VALUES (?,?,?,?,?,?,?)',
            (shard['plan']['scopeId'], shard['plan']['snapshotId'], shard['plan']['profileId'],
             planner.digest(result), body, actor, reason))
        publication.commit()
    finally:
        publication.close()
    return dict(digest=digest, publicationDigest=planner.digest(result), edgeCount=len(result['edges']),
                missing=len(result['missing']))
