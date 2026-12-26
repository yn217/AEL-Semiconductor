"""Build a source-bound reference inventory for a planner shard."""
import json
import re

import ai_task_planner as planner
import planner_workbench as wb
import reference_resolution as rr
from security_confidentiality import check_relative_path


def inventory(root, shard):
    path = check_relative_path(root, '.sael/coverage/identity.sqlite3')
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, '.sael/coverage/identity.sqlite3' + suffix)
    db = wb.readonly(path)
    documents, missing, scanned = {}, [], []
    try:
        for oid, ref in shard['occurrenceRefs'].items():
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
                note='Shard scope only. Semantic reference discovery remains pending.')


def action(root, shard, db, operation, actor, reason, payload):
    result = inventory(root, shard)
    digest = planner.digest(result)
    if operation == 'reference-preview':
        return dict(result, previewDigest=digest)
    if operation != 'reference-save' or not isinstance(payload, dict) or payload.get('previewDigest') != digest:
        raise ValueError('current reference preview required')
    db.execute('CREATE TABLE IF NOT EXISTS reference_inventories '
               '(digest TEXT PRIMARY KEY, body TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL)')
    db.execute('INSERT OR IGNORE INTO reference_inventories VALUES (?,?,?,?)',
               (digest, json.dumps(result, ensure_ascii=False), actor, reason))
    return dict(digest=digest, edgeCount=len(result['edges']), missing=len(result['missing']))
