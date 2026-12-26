"""Local, revision-checked comment threads. Review approvals remain independent."""
import json
import sqlite3
import uuid
from contextlib import closing

import review_comments as comments
from reviews import Conflict
from source_index import cache_dir


def _connect(project):
    db = sqlite3.connect(cache_dir(project) / 'review-comments.sqlite3', timeout=5)
    db.execute('CREATE TABLE IF NOT EXISTS threads (id TEXT PRIMARY KEY, profile TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL)')
    return db


def list_threads(project, model, anchor=None, target=None):
    with closing(_connect(project)) as db:
        rows = db.execute('SELECT body FROM threads WHERE profile=? ORDER BY rowid DESC LIMIT 1000', (model.profile,))
        threads = [json.loads(row[0]) for row in rows]
    return [t for t in threads if (anchor is None and target is None) or
            (anchor is not None and anchor in t['anchorRefs']) or (target is not None and target in t['targetRefs'])]


def _anchor(model, anchor):
    record = model.records.get(anchor, {}) if isinstance(anchor, str) else {}
    if record.get('kind') != 'Anchor' or anchor not in model.resolved:
        raise ValueError('A current resolved anchor is required')


def update(project, model, request):
    if request.get('snapshotId') != model.snapshot_id or request.get('profileId') != model.profile:
        raise Conflict('Snapshot or profile changed')
    actor, op = request.get('actorId'), request.get('operation')
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 200:
        raise ValueError('Actor required')
    with closing(_connect(project)) as db:
        db.execute('BEGIN IMMEDIATE')
        try:
            if op == 'create':
                anchors = request.get('anchorRefs')
                targets = request.get('targetRefs')
                if not isinstance(anchors, list) or not isinstance(targets, list) or not targets:
                    raise ValueError('Anchors and targets required')
                for anchor in anchors:
                    _anchor(model, anchor)
                if any(not isinstance(t, str) or t not in model.records for t in targets):
                    raise ValueError('Unknown target')
                thread = comments.create_thread('THREAD-' + uuid.uuid4().hex, model.snapshot_id, model.profile,
                                                anchors, targets, actor, request.get('body'))
            else:
                row = db.execute('SELECT body FROM threads WHERE id=? AND profile=?',
                                 (request.get('threadId'), model.profile)).fetchone()
                if not row:
                    raise ValueError('Thread unavailable')
                thread = json.loads(row[0])
                if thread['baseSnapshotId'] != model.snapshot_id and op != 'reanchor':
                    raise Conflict('Thread belongs to an older snapshot; review anchors first')
                revision = request.get('expectedRevision')
                if op == 'reply':
                    thread = comments.reply(thread, revision, actor, request.get('body'), reply_to=request.get('replyTo'))
                elif op == 'resolve':
                    thread = comments.resolve(thread, revision, actor, request.get('reason'))
                elif op == 'reopen':
                    thread = comments.reopen(thread, revision, actor)
                elif op == 'edit':
                    thread = comments.edit_comment(thread, revision, actor, request.get('commentId'), request.get('body'))
                elif op == 'reanchor':
                    mapping = request.get('anchors')
                    if not isinstance(mapping, dict) or set(mapping) != set(thread['anchorRefs']):
                        raise ValueError('Explicit replacement required for every anchor')
                    for replacement in mapping.values():
                        _anchor(model, replacement)
                    for old, replacement in mapping.items():
                        thread = comments.accept_reanchor(thread, revision, actor, old, replacement)
                        revision = thread['revision']
                    thread['baseSnapshotId'] = model.snapshot_id
                    if thread['status'] == 'stale':
                        thread['status'] = 'reopened'
                else:
                    raise ValueError('Unknown comment operation')
            db.execute('INSERT OR REPLACE INTO threads VALUES (?,?,?,?)',
                       (thread['id'], model.profile, thread['revision'], json.dumps(thread, ensure_ascii=False)))
            db.commit()
            return thread
        except Exception:
            db.rollback()
            raise
