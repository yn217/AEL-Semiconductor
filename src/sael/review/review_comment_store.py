"""Local, revision-checked comment threads. Review approvals remain independent."""
import json
import hashlib
import re
import sqlite3
import uuid
import unicodedata
from difflib import unified_diff
from copy import deepcopy
from contextlib import closing

import review_comments as comments
from reviews import Conflict
from source_index import cache_dir


def _connect(project):
    db = sqlite3.connect(cache_dir(project) / 'review-comments.sqlite3', timeout=5)
    db.execute('CREATE TABLE IF NOT EXISTS threads (id TEXT PRIMARY KEY, profile TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL)')
    db.execute('CREATE INDEX IF NOT EXISTS threads_profile ON threads(profile)')
    db.execute('CREATE TABLE IF NOT EXISTS thread_search (id TEXT PRIMARY KEY, text TEXT NOT NULL)')
    db.execute('''CREATE TABLE IF NOT EXISTS thread_receipts (
        profile TEXT NOT NULL, request_id TEXT NOT NULL, digest TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY(profile, request_id))''')
    return db


def _request_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', value):
        raise ValueError('Invalid request ID')
    return value


def submission_receipt(project, model, request_id):
    request_id = _request_id(request_id)
    with closing(_connect(project)) as db:
        row = db.execute('SELECT result FROM thread_receipts WHERE profile=? AND request_id=?',
                         (model.profile, request_id)).fetchone()
    return json.loads(row[0]) if row else None


def cancel_submission(project, model, request_id):
    """Prevent a delayed request from committing after the user abandons it."""
    request_id = _request_id(request_id)
    with closing(_connect(project)) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT result FROM thread_receipts WHERE profile=? AND request_id=?',
                         (model.profile, request_id)).fetchone()
        if row:
            db.commit()
            return json.loads(row[0])
        db.execute('INSERT INTO thread_receipts VALUES (?,?,?,?)', (model.profile, request_id, '', 'null'))
        db.commit()
    return None


def _public(thread):
    return {key: value for key, value in thread.items() if key != 'anchorBindings'}


def list_threads(project, model, anchor=None, target=None):
    return thread_page(project, model, anchor, target, limit=1000)['threads']


def _search_key(value):
    return unicodedata.normalize("NFKC", value).casefold()


def _search_fields(thread):
    fields = [thread['id'], *thread['anchorRefs'], *thread['targetRefs']]
    for comment in thread.get('comments', ()):
        fields.extend((comment.get('actorId', ''), comment.get('body', '')))
    return [_search_key(field) for field in fields]


def thread_page(project, model, anchor=None, target=None, offset=0, limit=50, status=None, query="", thread_id=None):
    if (type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 1000
            or status not in (None, 'open', 'resolved', 'stale', 'reopened')
            or not isinstance(query, str) or len(query) > 128 or "\0" in query
            or (thread_id is not None and (not isinstance(thread_id, str) or len(thread_id) > 128))):
        raise ValueError('Invalid thread page')
    query = _search_key(query.strip())
    counts = dict.fromkeys(('open', 'resolved', 'stale', 'reopened'), 0)
    total, result = 0, []
    with closing(_connect(project)) as db:
        if thread_id is not None:
            rows = db.execute('SELECT body FROM threads WHERE profile=? AND id=?', (model.profile, thread_id))
        elif query:
            # Older databases may lack a projection. Verify individual fields below.
            rows = db.execute("""SELECT t.body FROM threads t LEFT JOIN thread_search s ON s.id=t.id
                WHERE t.profile=? AND (s.text IS NULL OR instr(s.text,?)>0) ORDER BY t.rowid DESC""",
                (model.profile, query))
        else:
            rows = db.execute('SELECT body FROM threads WHERE profile=? ORDER BY rowid DESC', (model.profile,))
        for row in rows:
            thread = json.loads(row[0])
            if ((anchor is None and target is None) or (anchor is not None and anchor in thread['anchorRefs'])
                    or (target is not None and target in thread['targetRefs'])):
                if query:
                    if not any(query in field for field in _search_fields(thread)):
                        continue
                state = 'stale' if thread['baseSnapshotId'] != model.snapshot_id else thread['status']
                if state in counts:
                    counts[state] += 1
                if status is not None and state != status:
                    continue
                if offset <= total < offset + limit:
                    result.append(_public(thread))
                total += 1
    return dict(threads=result, total=total, offset=offset, counts=counts,
                nextOffset=offset + len(result) if offset + len(result) < total else None)


def preview_diff(original, candidate):
    """Bound the displayed diff; source content remains plain text."""
    old, new = original.splitlines(), candidate.splitlines()
    limited = len(old) > 2000 or len(new) > 2000
    lines = unified_diff(old[:2000], new[:2000], fromfile='旧原文', tofile='候補原文', lineterm='')
    text = '\n'.join(lines)
    return dict(diff=text[:65536], truncated=limited or len(text) > 65536)


def _anchor(model, anchor):
    record = model.records.get(anchor, {}) if isinstance(anchor, str) else {}
    if record.get('kind') != 'Anchor' or anchor not in model.resolved:
        raise ValueError('A current resolved anchor is required')


def _binding(model, anchor):
    record = deepcopy(model.records[anchor])
    if anchor in getattr(model, 'anchor_spans', {}):
        record['snapshot']['span'] = deepcopy(model.anchor_spans[anchor])
    source = getattr(model, 'sources', {}).get(record.get('artifact'))
    if source:
        record['snapshot']['contentHash'] = source.hash
    # The original digest and locator remain pinned even if the ID is reused.
    return record


def current_anchor_binding(model, anchor):
    _anchor(model, anchor)
    return _binding(model, anchor)


def thread_anchor_binding(project, model, thread_id, anchor_id):
    with closing(_connect(project)) as db:
        row = db.execute('SELECT body FROM threads WHERE id=? AND profile=?', (thread_id, model.profile)).fetchone()
    if not row:
        raise ValueError('Thread unavailable')
    thread = json.loads(row[0])
    if anchor_id not in thread['anchorRefs']:
        raise ValueError('Anchor is not part of this thread')
    return thread.get('anchorBindings', {}).get(anchor_id)


def update(project, model, request):
    if request.get('snapshotId') != model.snapshot_id or request.get('profileId') != model.profile:
        raise Conflict('Snapshot or profile changed')
    actor, op = request.get('actorId'), request.get('operation')
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 200:
        raise ValueError('Actor required')
    request_id = _request_id(request['requestId']) if 'requestId' in request else None
    digest = (hashlib.sha256(json.dumps(request, sort_keys=True, separators=(',', ':'),
              ensure_ascii=False, allow_nan=False).encode()).hexdigest() if request_id else None)
    with closing(_connect(project)) as db:
        db.execute('BEGIN IMMEDIATE')
        try:
            if request_id:
                receipt = db.execute('SELECT digest,result FROM thread_receipts WHERE profile=? AND request_id=?',
                                     (model.profile, request_id)).fetchone()
                if receipt:
                    if not receipt[0]:
                        raise Conflict('Submission was canceled')
                    if receipt[0] != digest:
                        raise Conflict('Request ID was already used for a different submission')
                    db.commit()
                    return json.loads(receipt[1])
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
                thread['anchorBindings'] = {a: _binding(model, a) for a in anchors}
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
                    if len(set(mapping.values())) != len(mapping):
                        raise ValueError('Each anchor requires a distinct replacement')
                    original_anchors = list(thread['anchorRefs'])
                    for old, replacement in mapping.items():
                        thread = comments.accept_reanchor(thread, revision, actor, old, replacement)
                        revision = thread['revision']
                    # Apply the mapping simultaneously, including swaps such as A→B, B→A.
                    thread['anchorRefs'] = [mapping[a] for a in original_anchors]
                    thread['baseSnapshotId'] = model.snapshot_id
                    thread['anchorBindings'] = {a: _binding(model, a) for a in thread['anchorRefs']}
                    if thread['status'] == 'stale':
                        thread['status'] = 'reopened'
                else:
                    raise ValueError('Unknown comment operation')
            db.execute('INSERT OR REPLACE INTO threads VALUES (?,?,?,?)',
                       (thread['id'], model.profile, thread['revision'], json.dumps(thread, ensure_ascii=False)))
            db.execute('INSERT OR REPLACE INTO thread_search VALUES (?,?)',
                       (thread['id'], '\n'.join(_search_fields(thread))))
            if request_id:
                db.execute('INSERT INTO thread_receipts VALUES (?,?,?,?)',
                           (model.profile, request_id, digest, json.dumps(_public(thread), ensure_ascii=False)))
            db.commit()
            return _public(thread)
        except Exception:
            db.rollback()
            raise
