"""Local, explicitly assigned coverage reprocessing requests."""
from contextlib import closing
import hashlib
import json
import re

import coverage_resolution as resolution
import coverage_workbench as ledger
from reference_workbench import scope_binding


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                      separators=(',', ':')).encode()).hexdigest()


def plan(root, scope, sid, ids, assignee, reason):
    if not isinstance(assignee, str) or not 1 <= len(assignee.strip()) <= 128:
        raise ValueError('担当者を指定してください。')
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 2000:
        raise ValueError('再処理理由を指定してください。')
    p = resolution.preview(root, scope, sid, ids)
    if not p['targets']:
        raise ValueError('再処理可能な残件がありません。')
    body = dict(binding=scope_binding(scope), snapshotId=sid, family=p['family'], axis=p['axis'],
                targets=sorted(x['id'] for x in p['targets']), skipped=p['skipped'],
                assignee=assignee.strip(), reason=reason.strip(), execution='NOT_STARTED')
    return dict(plan=body, previewDigest=_digest(body))


def assign(root, scope, sid, ids, assignee, reason, preview_digest):
    proposal = plan(root, scope, sid, ids, assignee, reason)
    if proposal['previewDigest'] != preview_digest:
        raise ValueError('再処理対象が変更されました。プレビューを更新してください。')
    body, key = proposal['plan'], proposal['previewDigest']
    with closing(ledger.open_db(root)) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS reprocessing_requests
          (binding TEXT, id TEXT, snapshot TEXT, body TEXT, PRIMARY KEY(binding,id))''')
        db.execute('INSERT OR IGNORE INTO reprocessing_requests VALUES (?,?,?,?)',
                   (body['binding'], key, sid, json.dumps(body, ensure_ascii=False)))
    return dict(requestId=key, status='ASSIGNED', execution='NOT_STARTED', approval='NOT_APPLIED')


def requests(root, scope, sid, offset=0):
    if type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError('Invalid request offset')
    import coverage_dashboard
    db = coverage_dashboard.readonly(root, 'metrics.sqlite3')
    if db is None:
        return dict(items=[], nextOffset=None)
    with closing(db):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='reprocessing_requests'").fetchone():
            return dict(items=[], nextOffset=None)
        rows = db.execute('SELECT id,body FROM reprocessing_requests WHERE binding=? AND snapshot=? '
                          'ORDER BY rowid DESC LIMIT 21 OFFSET ?', (scope_binding(scope), sid, offset)).fetchall()
        return dict(items=[dict(requestId=k, **json.loads(b)) for k, b in rows[:20]],
                    nextOffset=offset+20 if len(rows)>20 else None)


def queue_preview(root, scope, sid, request_id):
    """Resolve a saved perspective assignment to the exact upstream obligations."""
    import coverage_dashboard
    import coverage_sources
    import extraction_perspectives as perspectives
    import ai_task_planner as planner
    if not isinstance(request_id, str) or not re.fullmatch('[0-9a-f]{64}', request_id):
        raise ValueError('Invalid assignment ID')
    db = coverage_dashboard.readonly(root, 'metrics.sqlite3')
    if db is None:
        raise ValueError('Assignment unavailable')
    with closing(db):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='reprocessing_requests'").fetchone():
            raise ValueError('Assignment unavailable')
        row = db.execute('SELECT body FROM reprocessing_requests WHERE binding=? AND snapshot=? AND id=?',
                         (scope_binding(scope), sid, request_id)).fetchone()
        selection = ledger._row(db, scope_binding(scope), sid)['selection']
    if not row:
        raise ValueError('Assignment unavailable')
    assignment = json.loads(row[0])
    if assignment['family'] != 'COV-004':
        raise ValueError('観点網羅性の割当のみ AI 再処理キューに接続できます。')
    if len(assignment['reason']) > 500:
        raise ValueError('観点再処理の理由は500文字以内です。')
    current = resolution.preview(root, scope, sid, assignment['targets'])
    if current['skipped'] or len(current['targets']) != len(assignment['targets']):
        raise ValueError('残件が変更されました。割当を見直してください。')
    library = perspectives.common_library()
    try:
        pdb = coverage_sources.open_store(root, 'perspectives.sqlite3')
    except ValueError as exc:
        if str(exc) != 'upstream store unavailable':
            raise
    else:
        with closing(pdb):
            row = pdb.execute('SELECT body FROM selections JOIN libraries USING(scope,generation,digest) '
                              'WHERE scope=? AND generation=?',
                              (scope['coverageScopeId'], scope['generation'])).fetchone()
            if row:
                library = json.loads(row[0])
    active = {p['perspectiveId']: p['revision'] for p in perspectives.active_perspectives(library)}
    if (selection.get('library') == 'COMMON' and
            perspectives.library_digest(library) != perspectives.library_digest(perspectives.common_library())):
        raise ValueError('共通観点と現在の選択ライブラリが異なります。')
    entries = {e['entryId']: e for e in scope['entries'] if e['processingRole'] == 'PRIMARY'}
    targets = []
    for item in current['targets']:
        if len(item['refs']) != 2:
            raise ValueError('観点の根拠参照が不足しています。')
        entry_id, pid = item['refs']
        entry, revision = entries.get(entry_id), active.get(pid)
        if (not entry or not entry.get('occurrenceId') or revision is None or
                planner.digest([entry_id, pid, revision]) != item['id']):
            raise ValueError('観点または原文の版が変更されました。')
        targets.append(dict(memberId=item['id'], occurrenceId=entry['occurrenceId'], perspectiveId=pid, revision=revision))
    body = dict(requestId=request_id, binding=scope_binding(scope), generation=scope['generation'],
                libraryDigest=perspectives.library_digest(library), targets=targets,
                actor=assignment['assignee'], reason=assignment['reason'], externalSend=False)
    return dict(plan=body, previewDigest=_digest(body))


def queue(root, scope, sid, request_id, preview_digest):
    from sael.core import perspective_workbench
    proposal = queue_preview(root, scope, sid, request_id)
    if proposal['previewDigest'] != preview_digest:
        raise ValueError('再処理キューの内容が変更されました。')
    p = proposal['plan']
    results = []
    for target in p['targets']:
        result = perspective_workbench.request_requeue(root, scope['snapshotId'], scope['profileId'],
            scope['coverageScopeId'], p['generation'], target['occurrenceId'], target['perspectiveId'],
            p['actor'], p['reason'], expected_library=p['libraryDigest'])
        results.append(dict(memberId=target['memberId'], **result))
    return dict(items=results, externalSend=False, execution='NOT_STARTED')
