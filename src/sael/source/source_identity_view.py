"""Bounded, read-only comparison of revisions in the project Source ID ledger."""
import json
import sqlite3
from contextlib import closing

from security_confidentiality import check_relative_path

LEDGER = '.sael/coverage/identity.sqlite3'


def ledger_path(root):
    path = check_relative_path(root, LEDGER)
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, LEDGER + suffix)
    return path


def connect(root, readonly=True):
    path = ledger_path(root)
    if not path.is_file():
        raise FileNotFoundError('Source ID ledger is unavailable')
    return sqlite3.connect(path.as_uri() + ('?mode=ro' if readonly else '?mode=rw'), uri=True, timeout=10)


def document_page(root, query='', after='', limit=50):
    if (not isinstance(query, str) or len(query) > 200 or not isinstance(after, str) or len(after) > 200
            or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError('Invalid document catalog window')
    with closing(connect(root)) as db:
        rows = db.execute('SELECT DISTINCT document_id FROM revisions WHERE document_id>? '
                          'AND instr(lower(document_id),lower(?))>0 ORDER BY document_id LIMIT ?',
                          (after, query, limit + 1)).fetchall()
    return dict(available=True, documents=[r[0] for r in rows[:limit]],
                next=rows[limit - 1][0] if len(rows) > limit else None)


def page(root, document=None, old=None, new=None, side='new', after=0, limit=50, relation=None, list_document=None):
    if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100 or side not in ('old', 'new'):
        raise ValueError('Invalid comparison window')
    if list_document is not None and (not isinstance(list_document, str) or not 1 <= len(list_document) <= 200):
        raise ValueError('Invalid document ID')
    with closing(connect(root)) as db:
        db.row_factory = sqlite3.Row
        from source_identity import RELATIONS
        if relation is not None and relation not in RELATIONS:
            raise ValueError('Invalid relation')
        has_targets = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lineage_targets'").fetchone())
        if document is None:
            where = ' WHERE document_id=?' if list_document is not None else ''
            args = (list_document,) if list_document is not None else ()
            rows = db.execute('SELECT * FROM revisions' + where + ' ORDER BY document_id,committed_at,revision_id,manifest_digest LIMIT ? OFFSET ?',
                              (*args, limit + 1, after)).fetchall()
            return dict(available=True, revisions=[dict(r) for r in rows[:limit]],
                        next=after + limit if len(rows) > limit else None)
        if not old or not new or len(old) != 2 or len(new) != 2:
            raise ValueError('Both revision and manifest digests are required')
        for rev in (old, new):
            if not db.execute('SELECT 1 FROM revisions WHERE document_id=? AND revision_id=? AND manifest_digest=?',
                              (document, *rev)).fetchone():
                raise KeyError('Revision unavailable')
        selected = old if side == 'old' else new
        condition, args = '', [document, *selected, after]
        if relation:
            field = 'from_occurrence' if side == 'old' else 'to_occurrence'
            target_join = 'LEFT JOIN lineage_targets lt ON lt.lineage_id=l.lineage_id ' if has_targets else ''
            target_match = 'COALESCE(lt.revision_id,t.revision_id)=? AND COALESCE(lt.manifest_digest,t.manifest_digest)=?' if has_targets else 't.revision_id=? AND t.manifest_digest=?'
            if side == 'new':
                target_match = '(f.occurrence_id IS NULL OR (f.revision_id=? AND f.manifest_digest=?))'
            condition = (f' AND EXISTS (SELECT 1 FROM lineage l LEFT JOIN occurrences f ON f.occurrence_id=l.from_occurrence '
                         f'LEFT JOIN occurrences t ON t.occurrence_id=l.to_occurrence {target_join}'
                         f'WHERE l.{field}=o.occurrence_id AND l.relation=? AND {target_match} '
                         'AND NOT EXISTS (SELECT 1 FROM lineage n WHERE n.supersedes=l.lineage_id))')
            args.extend([relation, *(new if side == 'old' else old)])
        rows = db.execute('SELECT o.rowid AS position,o.occurrence_id,o.source_id,o.local_id,o.kind,o.locator,o.content_hash,o.context_hash,'
                          'substr(o.text,1,4001) AS text FROM occurrences o WHERE o.document_id=? AND o.revision_id=? '
                          'AND o.manifest_digest=? AND o.rowid>?' + condition + ' ORDER BY o.rowid LIMIT ?',
                          (*args, limit + 1)).fetchall()
        items = []
        for r in rows[:limit]:
            item = dict(r)
            item['locator'] = json.loads(item['locator'])
            item['textTruncated'] = len(item['text'] or '') > 4000
            item['text'] = (item['text'] or '')[:4000]
            items.append(item)
        # Fetch all visible edges in one query. Bound ambiguous many-to-many evidence.
        if items:
            ids = [r['occurrence_id'] for r in items]
            field = 'from_occurrence' if side == 'old' else 'to_occurrence'
            placeholders = ','.join('?' for _ in ids)
            target_select = ',lt.revision_id AS target_rev,lt.manifest_digest AS target_manifest' if has_targets else ',NULL AS target_rev,NULL AS target_manifest'
            target_join = 'LEFT JOIN lineage_targets lt ON lt.lineage_id=l.lineage_id ' if has_targets else ''
            # Restrict the comparison before LIMIT. Other revision edges must
            # not consume the page's evidence budget.
            edge_filter = ''
            edge_args = list(ids)
            if has_targets:
                edge_filter += ' AND (lt.revision_id IS NULL OR (lt.revision_id=? AND lt.manifest_digest=?))'
                edge_args.extend(new)
            if side == 'old':
                edge_filter += ' AND (t.revision_id IS NULL OR (t.revision_id=? AND t.manifest_digest=?))'
                edge_args.extend(new)
                edge_filter += (' AND (t.revision_id IS NOT NULL OR lt.revision_id IS NOT NULL)'
                                if has_targets else ' AND t.revision_id IS NOT NULL')
            else:
                edge_filter += ' AND (f.revision_id IS NULL OR (f.revision_id=? AND f.manifest_digest=?))'
                edge_args.extend(old)
            edges = db.execute(f'SELECT l.*, f.source_id AS from_source,f.revision_id AS from_rev,f.manifest_digest AS from_manifest,'
                               'f.locator AS from_locator,substr(f.text,1,4001) AS from_text,'
                               't.revision_id AS to_rev,t.manifest_digest AS to_manifest,t.locator AS to_locator,'
                               'substr(t.text,1,4001) AS to_text' + target_select + ' FROM lineage l '
                               'LEFT JOIN occurrences f ON f.occurrence_id=l.from_occurrence '
                               'LEFT JOIN occurrences t ON t.occurrence_id=l.to_occurrence ' + target_join +
                               f'WHERE l.{field} IN ({placeholders}) AND NOT EXISTS '
                               '(SELECT 1 FROM lineage n WHERE n.supersedes=l.lineage_id)' + edge_filter +
                               ' ORDER BY l.lineage_id LIMIT 1001', edge_args).fetchall()
            by_id = {r['occurrence_id']: r for r in items}
            for item in items:
                item['edges'] = []
            for edge in edges[:1000]:
                other = 'to' if side == 'old' else 'from'
                expected = new if side == 'old' else old
                if side == 'old' and edge['to_rev'] is None and edge['target_rev'] is None:
                    continue  # A deletion without a target revision cannot be attributed to this comparison.
                if edge['target_rev'] is not None and (edge['target_rev'], edge['target_manifest']) != tuple(new):
                    continue
                if edge[other + '_rev'] is not None and (edge[other + '_rev'], edge[other + '_manifest']) != tuple(expected):
                    continue
                e = {k: edge[k] for k in ('lineage_id', 'relation', 'decision', 'decided_by', 'decided_at')}
                e['evidence'] = json.loads(edge['evidence'])
                e['otherOccurrence'] = edge[other + '_occurrence']
                e['fromSourceId'] = edge['from_source']
                e['otherLocator'] = json.loads(edge[other + '_locator']) if edge[other + '_locator'] else None
                e['otherTextTruncated'] = len(edge[other + '_text'] or '') > 4000
                e['otherText'] = (edge[other + '_text'] or '')[:4000]
                by_id[edge[field]]['edges'].append(e)
        else:
            edges = []
        return dict(available=True, items=items, edgesTruncated=len(edges) > 1000,
                    next=rows[limit - 1]['position'] if len(rows) > limit else None)


def edge_page(root, document, old, new, side, occurrence, after=0, limit=50):
    """Page comparison evidence for one occurrence, independently of other rows."""
    if (side not in ('old', 'new') or not isinstance(occurrence, str) or not 1 <= len(occurrence) <= 200
            or type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100
            or not old or not new or len(old) != 2 or len(new) != 2):
        raise ValueError('Invalid evidence window')
    with closing(connect(root)) as db:
        db.row_factory = sqlite3.Row
        for rev in (old, new):
            if not db.execute('SELECT 1 FROM revisions WHERE document_id=? AND revision_id=? AND manifest_digest=?',
                              (document, *rev)).fetchone():
                raise KeyError('Revision unavailable')
        selected = old if side == 'old' else new
        if not db.execute('SELECT 1 FROM occurrences WHERE occurrence_id=? AND document_id=? '
                          'AND revision_id=? AND manifest_digest=?', (occurrence, document, *selected)).fetchone():
            raise KeyError('Occurrence unavailable')
        targets = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lineage_targets'").fetchone())
        join = 'LEFT JOIN lineage_targets lt ON lt.lineage_id=l.lineage_id ' if targets else ''
        field = 'from_occurrence' if side == 'old' else 'to_occurrence'
        other = 't' if side == 'old' else 'f'
        expected = new if side == 'old' else old
        condition = f' AND ({other}.revision_id IS NULL OR ({other}.revision_id=? AND {other}.manifest_digest=?))'
        args = [document, occurrence, after, *expected]
        if targets:
            condition += ' AND (lt.revision_id IS NULL OR (lt.revision_id=? AND lt.manifest_digest=?))'
            args.extend(new)
        if side == 'old':
            condition += ' AND (t.revision_id IS NOT NULL' + (' OR lt.revision_id IS NOT NULL)' if targets else ')')
        rows = db.execute('SELECT l.*,f.source_id AS from_source,f.locator AS from_locator,'
                          'substr(f.text,1,4001) AS from_text,t.locator AS to_locator,substr(t.text,1,4001) AS to_text '
                          'FROM lineage l LEFT JOIN occurrences f ON f.occurrence_id=l.from_occurrence '
                          'LEFT JOIN occurrences t ON t.occurrence_id=l.to_occurrence ' + join +
                          f'WHERE l.document_id=? AND l.{field}=? AND l.lineage_id>? AND NOT EXISTS '
                          '(SELECT 1 FROM lineage n WHERE n.supersedes=l.lineage_id)' + condition +
                          ' ORDER BY l.lineage_id LIMIT ?', (*args, limit + 1)).fetchall()
        items = []
        for edge in rows[:limit]:
            prefix = 'to' if side == 'old' else 'from'
            text = edge[prefix + '_text'] or ''
            item = {k: edge[k] for k in ('lineage_id', 'relation', 'decision', 'decided_by', 'decided_at')}
            item.update(evidence=json.loads(edge['evidence']), otherOccurrence=edge[prefix + '_occurrence'],
                        fromSourceId=edge['from_source'], otherText=text[:4000], otherTextTruncated=len(text) > 4000,
                        otherLocator=json.loads(edge[prefix + '_locator']) if edge[prefix + '_locator'] else None)
            items.append(item)
        return dict(items=items, next=rows[limit - 1]['lineage_id'] if len(rows) > limit else None)


def group_page(root, document, revision, occurrence):
    from source_identity import group_plan
    with closing(connect(root)) as db:
        db.row_factory = sqlite3.Row
        return group_plan(db, document, revision, occurrence)


def review(root, model, body):
    """Resolve one pending correspondence after checking the actual source revision."""
    from source_identity import SourceLedger, Conflict
    from source_identity_import import stable_source_hash
    fields = {'document', 'revision', 'manifest', 'localId', 'occurrenceId', 'sourceId', 'sourcePath', 'actor', 'reason'}
    if set(body) - {'groupDigest'} != fields or any(not isinstance(body[k], str) or not 1 <= len(body[k]) <= 200
                                  for k in fields - {'sourceId', 'sourcePath', 'reason'}):
        raise ValueError('Invalid source review')
    if 'groupDigest' in body and (not isinstance(body['groupDigest'], str) or len(body['groupDigest']) != 64 or
                                  any(c not in '0123456789abcdef' for c in body['groupDigest']) or body['sourceId'] is not None):
        raise ValueError('Invalid group review')
    if (not isinstance(body['sourcePath'], str) or len(body['sourcePath']) > 1000 or
            not isinstance(body['reason'], str) or not 1 <= len(body['reason'].strip()) <= 1000 or
            (body['sourceId'] is not None and (not isinstance(body['sourceId'], str) or len(body['sourceId']) > 200))):
        raise ValueError('Source path, decision and reason are required')
    path = check_relative_path(root, body['sourcePath'])
    roots = [check_relative_path(root, p) for p in model.config['roots']['specs']]
    if path.suffix.lower() not in ('.md', '.pdf', '.docx') or not any(path.is_relative_to(p) for p in roots):
        raise ValueError('Source must be a project specification')
    ledger = SourceLedger(ledger_path(root)) if ledger_path(root).is_file() else None
    if ledger is None:
        raise FileNotFoundError('Source ID ledger is unavailable')
    try:
        if 'groupDigest' in body:
            ids = ledger.resolve_group(body['document'], (body['revision'], body['manifest']), body['occurrenceId'],
                body['groupDigest'], lambda: stable_source_hash(path), body['actor'], body['reason'].strip())
            return dict(sourceIds=ids, occurrenceId=body['occurrenceId'])
        sid = ledger.resolve_pending(body['document'], (body['revision'], body['manifest']), body['localId'],
            body['sourceId'], actor=body['actor'], expected_occurrence=body['occurrenceId'],
            source_hash=lambda: stable_source_hash(path), reason=body['reason'].strip())
        return dict(sourceId=sid, occurrenceId=body['occurrenceId'])
    finally:
        ledger.close()
