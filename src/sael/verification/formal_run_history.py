"""Local execution audit, separate from accepted solver results."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3
from uuid import uuid4

from security_confidentiality import check_relative_path


def _path(root):
    name = '.sael/coverage/formal.sqlite3'
    path = check_relative_path(root, name)
    for suffix in ('-wal', '-shm', '-journal'):
        check_relative_path(root, name + suffix)
    return path


def _now():
    return datetime.now(timezone.utc).isoformat()


def start(root, binding, model, actor, reason, preview):
    run = uuid4().hex
    with closing(sqlite3.connect(_path(root), timeout=30)) as db, db:
        db.execute('''CREATE TABLE IF NOT EXISTS formal_execution_events
            (binding TEXT, model TEXT, run TEXT PRIMARY KEY, body TEXT)''')
        body = dict(runId=run, started=_now(), status='STARTED', actor=actor,
                    reason=reason, previewDigest=preview)
        db.execute('INSERT INTO formal_execution_events VALUES (?,?,?,?)',
                   (binding, model, run, json.dumps(body)))
    return run


def finish(root, binding, model, run, status):
    if status not in ('COMPLETED', 'CANCELED', 'ERROR'):
        raise ValueError('Invalid execution status')
    with closing(sqlite3.connect(_path(root), timeout=30)) as db, db:
        row = db.execute('SELECT body FROM formal_execution_events WHERE binding=? AND model=? AND run=?',
                         (binding, model, run)).fetchone()
        if not row:
            raise ValueError('Execution event unavailable')
        body = json.loads(row[0])
        if body['status'] != 'STARTED':
            raise ValueError('Execution event already finalized')
        body.update(status=status, finished=_now())
        db.execute('UPDATE formal_execution_events SET body=? WHERE run=?', (json.dumps(body), run))


def page(db, binding, model, offset=0):
    if type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError('Invalid execution history offset')
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='formal_execution_events'").fetchone():
        return dict(items=[], next=None)
    rows = db.execute('SELECT body FROM formal_execution_events WHERE binding=? AND model=? '
                      'ORDER BY rowid DESC LIMIT 21 OFFSET ?', (binding, model, offset)).fetchall()
    return dict(items=[json.loads(r[0]) for r in rows[:20]], next=offset+20 if len(rows)>20 else None)
