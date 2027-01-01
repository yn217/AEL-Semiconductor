"""Local candidate GapAction journal. Approval authority is supplied by Core.

This store does not publish source edits or grant reviews. All head changes
and journal entries are committed in the same SQLite transaction.
"""
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from gap_review import GapConflict, GapState, apply_action


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _view(state):
    return dict(review=state.review, disposition=state.disposition, head=state.head)


def _state(raw):
    data = json.loads(raw)
    for key in ('target_refs', 'inspected_units', 'missing_units', 'history'):
        data[key] = tuple(data[key])
    return GapState(**data)


def _has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


class GapJournal:
    """Use a caller-controlled local database path, outside the source sidecar."""

    def __init__(self, path):
        self.path = path

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def _read_connect(self):
        return sqlite3.connect(Path(self.path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)

    def _ensure_tables(self, db):
        db.execute('CREATE TABLE IF NOT EXISTS gap_state (gap_id TEXT PRIMARY KEY, state TEXT NOT NULL)')
        db.execute('''CREATE TABLE IF NOT EXISTS gap_action (
            action_id TEXT PRIMARY KEY, gap_id TEXT NOT NULL REFERENCES gap_state(gap_id),
            payload TEXT NOT NULL, applied INTEGER NOT NULL, result TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS gap_version (
            gap_id TEXT NOT NULL REFERENCES gap_state(gap_id), revision INTEGER NOT NULL,
            state TEXT NOT NULL, PRIMARY KEY(gap_id, revision))''')

    def _ensure_log(self, db):
        """Create the append-only log once inside the caller's write transaction."""
        if _has_table(db, 'gap_log'):
            db.execute('CREATE INDEX IF NOT EXISTS gap_log_by_gap_seq ON gap_log(gap_id,seq)')
            return
        db.execute('''CREATE TABLE gap_log (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, action_id TEXT NOT NULL, gap_id TEXT NOT NULL,
            kind TEXT NOT NULL, payload TEXT NOT NULL, applied INTEGER NOT NULL,
            at TEXT, previous TEXT, after TEXT NOT NULL)''')
        db.executemany('INSERT INTO gap_log (action_id,gap_id,kind,payload,applied,at,previous,after) '
                       'VALUES (?,?,?,?,?,?,?,?)', [row[1:] for row in self._legacy_rows(db)])
        db.execute('CREATE INDEX IF NOT EXISTS gap_log_by_gap_seq ON gap_log(gap_id,seq)')

    def _legacy_rows(self, db):
        """Project pre-log history without changing the database."""
        notes = {}
        if _has_table(db, 'gap_approval_meta'):
            notes = {row[0]: row[1:] for row in db.execute(
                'SELECT action_id,seq,at,previous,after FROM gap_approval_meta')}
        legacy = []
        if _has_table(db, 'gap_action'):
            for action_id, gap_id, payload, applied, result in db.execute(
                    'SELECT action_id,gap_id,payload,applied,result FROM gap_action ORDER BY rowid'):
                seq, at, previous, _ = notes.get(action_id, (0, None, None, None))
                legacy.append((seq, action_id, gap_id, 'action', payload, applied, at, previous,
                               _encode(_view(_state(result)))))
        if _has_table(db, 'gap_reassessment'):
            for action_id, gap_id, payload in db.execute(
                    'SELECT action_id,gap_id,payload FROM gap_reassessment ORDER BY rowid'):
                seq, at, previous, after = notes.get(action_id, (0, None, None, None))
                legacy.append((seq, action_id, gap_id, 'reassess', payload, 1, at, previous, after))
        legacy.sort(key=lambda row: row[0])
        return legacy

    def _log(self, db, action_id, gap_id, kind, payload, applied, previous, after):
        at = datetime.now(timezone.utc).isoformat(timespec='seconds')
        db.execute('INSERT INTO gap_log (action_id,gap_id,kind,payload,applied,at,previous,after) '
                   'VALUES (?,?,?,?,?,?,?,?)',
                   (action_id, gap_id, kind, payload, int(applied), at, _encode(previous), _encode(after)))

    def _check_request_kind(self, db, request_id, kind):
        """Action and reassessment IDs share one namespace, including pending requests."""
        other = 'gap_reassessment' if kind == 'action' else 'gap_action'
        if _has_table(db, other) and db.execute(
                f'SELECT 1 FROM {other} WHERE action_id=?', (request_id,)).fetchone():
            raise GapConflict('Request ID reused for a different operation')

    def _initialize(self, db, state, *, allow_new_version=False):
        if (state.review, state.disposition, state.head, state.history) != ('candidate', 'open', None, ()):
            raise ValueError('Initial candidate required')
        raw = _encode(asdict(state))
        old = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (state.gap_id,)).fetchone()
        if old:
            existing = _state(old[0])
            if (existing.revision, existing.digest, existing.profile) != (state.revision, state.digest, state.profile):
                if (not allow_new_version or state.profile != existing.profile
                        or state.revision <= existing.revision or state.digest == existing.digest):
                    raise GapConflict('Gap identity already registered with a different version')
                # A reviewed action against the new canonical revision starts a
                # fresh chain. Preserve the old head in the same transaction.
                db.execute('INSERT INTO gap_version VALUES (?,?,?)',
                           (existing.gap_id, existing.revision, old[0]))
                db.execute('UPDATE gap_state SET state=? WHERE gap_id=?', (raw, state.gap_id))
                return state
            return existing
        db.execute('INSERT INTO gap_state VALUES (?,?)', (state.gap_id, raw))
        return state

    def initialize(self, state):
        """Register a Core-derived initial candidate; never replace an existing head."""
        with closing(self._connect()) as db, db:
            self._ensure_tables(db)
            db.execute('BEGIN IMMEDIATE')
            self._ensure_log(db)
            return self._initialize(db, state)

    def read(self, gap_id):
        if not Path(self.path).exists():
            raise KeyError(gap_id)
        with closing(self._read_connect()) as db:
            try:
                row = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (gap_id,)).fetchone()
            except sqlite3.OperationalError as error:
                if 'no such table: gap_state' not in str(error):
                    raise
                row = None
        if not row:
            raise KeyError(gap_id)
        return _state(row[0])

    def _remember_basis(self, db, state, gap):
        raw = _encode(gap)
        db.execute('''CREATE TABLE IF NOT EXISTS gap_basis (
            gap_id TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(gap_id, revision))''')
        prior = db.execute('SELECT payload FROM gap_basis WHERE gap_id=? AND revision=?',
                           (state.gap_id, state.revision)).fetchone()
        if prior and prior[0] != raw:
            raise GapConflict('Gap basis changed')
        db.execute('INSERT OR IGNORE INTO gap_basis VALUES (?,?,?)', (state.gap_id, state.revision, raw))

    def remember_basis(self, state, gap):
        """Keep the exact candidate basis for later independent re-evaluation."""
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._remember_basis(db, state, gap)

    def basis(self, gap_id, revision):
        if not Path(self.path).exists():
            raise KeyError((gap_id, revision))
        with closing(self._read_connect()) as db:
            row = (db.execute('SELECT payload FROM gap_basis WHERE gap_id=? AND revision=?',
                              (gap_id, revision)).fetchone() if _has_table(db, 'gap_basis') else None)
        if not row:
            raise KeyError((gap_id, revision))
        return json.loads(row[0])

    def advance_version(self, candidate, *, expected_revision, expected_digest, expected_head, review_event=None):
        """Start a new Core-derived candidate chain, retaining the previous head."""
        if (candidate.review, candidate.disposition, candidate.head, candidate.history) != (
                'candidate', 'open', None, ()):
            raise ValueError('New candidate required')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._ensure_log(db)
            if review_event is not None:
                self._check_request_kind(db, review_event['id'], 'reassess')
                db.execute('''CREATE TABLE IF NOT EXISTS gap_reassessment (
                    action_id TEXT PRIMARY KEY, gap_id TEXT NOT NULL, payload TEXT NOT NULL)''')
                prior = db.execute('SELECT payload FROM gap_reassessment WHERE action_id=?',
                                   (review_event['id'],)).fetchone()
                if prior:
                    if prior[0] != _encode(review_event):
                        raise GapConflict('Reassessment ID reused')
                    row = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (candidate.gap_id,)).fetchone()
                    return _state(row[0])
            row = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (candidate.gap_id,)).fetchone()
            if not row:
                raise KeyError(candidate.gap_id)
            old = _state(row[0])
            if (old.revision, old.digest, old.head) != (expected_revision, expected_digest, expected_head):
                raise GapConflict('Previous gap version or head changed')
            if candidate.profile != old.profile or candidate.revision <= old.revision or candidate.digest == old.digest:
                raise ValueError('A newer semantic version of the same profile is required')
            db.execute('INSERT INTO gap_version VALUES (?,?,?)', (old.gap_id, old.revision, row[0]))
            db.execute('UPDATE gap_state SET state=? WHERE gap_id=?', (_encode(asdict(candidate)), candidate.gap_id))
            if review_event is not None:
                db.execute('INSERT INTO gap_reassessment VALUES (?,?,?)',
                           (review_event['id'], candidate.gap_id, _encode(review_event)))
                self._log(db, review_event['id'], candidate.gap_id, 'reassess', _encode(review_event), True,
                          _view(old), _view(candidate))
        return candidate

    def history(self, gap_id):
        """Approval-history entries (GapApprovalEntry) in submission order, pending and re-evaluations included.

        Rows stored before timestamps were recorded have at and previousState set to None.
        """
        if not Path(self.path).exists():
            return []
        with closing(self._read_connect()) as db:
            if _has_table(db, 'gap_log'):
                rows = db.execute('SELECT kind,payload,applied,at,previous,after FROM gap_log '
                                  'WHERE gap_id=? ORDER BY seq', (gap_id,)).fetchall()
            else:
                rows = [row[3:] for row in self._legacy_rows(db) if row[2] == gap_id]
        return [self._history_entry(gap_id, row) for row in rows]

    @staticmethod
    def _history_entry(gap_id, row):
        kind, payload, applied, at, previous, after = row
        event, view = json.loads(payload), json.loads(after)
        if kind == 'reassess':
            who = dict(actionId=event['id'], gapRef=gap_id, gapRevision=event['expectedRevision'],
                       gapDigest=event['expectedDigest'], profileId=event['profileId'],
                       previousActionId=event['previousActionId'], action='reassess',
                       actorId=event['actorId'], reason=event['reason'])
        else:
            who = dict(actionId=event['id'], gapRef=event['gapRef'], gapRevision=event['gapRevision'],
                       gapDigest=event['gapDigest'], profileId=event['profileId'],
                       previousActionId=event['previousActionId'], action=event['action'],
                       actorId=event.get('actorId'), reason=event.get('reason'))
        return dict(kind='GapApprovalEntry', **who, at=at,
                    previousState=json.loads(previous) if previous else None,
                    nextState=dict(view), applied=bool(applied), reviewAfter=view['review'],
                    dispositionAfter=view['disposition'], headAfter=view['head'])

    def history_page(self, gap_id, after=0, limit=50):
        """Read an append-only page by global sequence without creating a journal."""
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Invalid history page')
        if not Path(self.path).exists():
            return [], None
        with closing(self._read_connect()) as db:
            if _has_table(db, 'gap_log'):
                rows = db.execute('SELECT seq,kind,payload,applied,at,previous,after FROM gap_log '
                                  'WHERE gap_id=? AND seq>? ORDER BY seq LIMIT ?',
                                  (gap_id, after, limit + 1)).fetchall()
            else:
                # Legacy rows receive the same sequence when _ensure_log migrates them.
                rows = [(i, *row[3:]) for i, row in enumerate(self._legacy_rows(db), 1)
                        if i > after and row[2] == gap_id][:limit + 1]
        page = rows[:limit]
        return [self._history_entry(gap_id, row[1:]) for row in page], (
            page[-1][0] if len(rows) > limit else None)

    def read_version(self, gap_id, revision):
        if not Path(self.path).exists():
            raise KeyError((gap_id, revision))
        with closing(self._read_connect()) as db:
            row = (db.execute('SELECT state FROM gap_version WHERE gap_id=? AND revision=?',
                              (gap_id, revision)).fetchone() if _has_table(db, 'gap_version') else None)
        if not row:
            raise KeyError((gap_id, revision))
        return _state(row[0])

    def submit(self, action, *, verify_review, references, snapshot_id, rechecks, basis=None, initial=None,
               gap_basis=None, allow_new_version=False):
        """Retry identical actions safely. Pending actions can later be reviewed."""
        payload = _encode(action)
        with closing(self._connect()) as db, db:
            if initial is not None:
                self._ensure_tables(db)
            db.execute('BEGIN IMMEDIATE')
            self._ensure_log(db)
            self._check_request_kind(db, action['id'], 'action')
            advanced = False
            if initial is not None:
                if initial.gap_id != action['gapRef']:
                    raise GapConflict('Initial gap identity differs')
                row = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (initial.gap_id,)).fetchone()
                advanced = bool(row and _state(row[0]).revision != initial.revision)
                self._initialize(db, initial, allow_new_version=allow_new_version)
            prior = db.execute('SELECT payload,applied,result FROM gap_action WHERE action_id=?',
                               (action['id'],)).fetchone()
            if prior:
                if prior[0] != payload:
                    # The action itself is immutable. A pending confirmation can
                    # be resubmitted by the same reviewer after acknowledging
                    # its limited scope. Record both attempts in the log.
                    old = json.loads(prior[0])
                    updated_ack = (not prior[1] and old.get('limitedScopeAcknowledged') is False
                                   and action.get('limitedScopeAcknowledged') is True
                                   and dict(old, limitedScopeAcknowledged=True) == action)
                    if not updated_ack:
                        raise GapConflict('Action ID reused with different content')
                if prior[1]:
                    current = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (action['gapRef'],)).fetchone()
                    state = _state(current[0]) if current else None
                    if not state or (state.revision, state.digest) != (
                            action['gapRevision'], action['gapDigest']):
                        raise GapConflict('Action belongs to an older gap version')
                    # A later action may already have advanced the head. A retry
                    # acknowledges the original action without returning stale UI state.
                    return state, True
            row = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (action['gapRef'],)).fetchone()
            if not row:
                raise KeyError(action['gapRef'])
            state = _state(row[0])
            result, applied = apply_action(state, action, verify_review=verify_review,
                references=references, snapshot_id=snapshot_id, rechecks=rechecks, basis=basis)
            if advanced and not applied:
                raise GapConflict('New gap version requires an approved action')
            if gap_basis is not None:
                self._remember_basis(db, state, gap_basis)
            raw = _encode(asdict(result))
            if prior:
                db.execute('UPDATE gap_action SET payload=?,applied=?,result=? WHERE action_id=?',
                           (payload, int(applied), raw, action['id']))
            else:
                db.execute('INSERT INTO gap_action VALUES (?,?,?,?,?)',
                           (action['id'], state.gap_id, payload, int(applied), raw))
            if not prior or (int(applied), raw) != (prior[1], prior[2]):
                self._log(db, action['id'], state.gap_id, 'action', payload, applied, _view(state), _view(result))
            if applied:
                db.execute('UPDATE gap_state SET state=? WHERE gap_id=?', (raw, state.gap_id))
        return result, applied
