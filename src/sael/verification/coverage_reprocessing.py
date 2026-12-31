"""Local, explicitly assigned coverage reprocessing requests."""
from contextlib import closing
import hashlib
import json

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
