"""Local candidate GapAction journal. Approval authority is supplied by Core.

This store does not publish source edits or grant reviews. All head changes
and journal entries are committed in the same SQLite transaction.
"""
from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3

from gap_review import GapConflict, GapState, apply_action


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _state(raw):
    data = json.loads(raw)
    for key in ('target_refs', 'inspected_units', 'missing_units', 'history'):
        data[key] = tuple(data[key])
    return GapState(**data)


class GapJournal:
    """Use a caller-controlled local database path, outside the source sidecar."""

    def __init__(self, path):
        self.path = path

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def initialize(self, state):
        """Register a Core-derived initial candidate; never replace an existing head."""
        if (state.review, state.disposition, state.head, state.history) != ('candidate', 'open', None, ()):
            raise ValueError('Initial candidate required')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS gap_state (gap_id TEXT PRIMARY KEY, state TEXT NOT NULL)')
            db.execute('''CREATE TABLE IF NOT EXISTS gap_action (
                action_id TEXT PRIMARY KEY, gap_id TEXT NOT NULL REFERENCES gap_state(gap_id),
                payload TEXT NOT NULL, applied INTEGER NOT NULL, result TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS gap_version (
                gap_id TEXT NOT NULL REFERENCES gap_state(gap_id), revision INTEGER NOT NULL,
                state TEXT NOT NULL, PRIMARY KEY(gap_id, revision))''')
            raw = _encode(asdict(state))
            old = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (state.gap_id,)).fetchone()
            if old:
                existing = _state(old[0])
                if (existing.revision, existing.digest, existing.profile) != (state.revision, state.digest, state.profile):
                    raise GapConflict('Gap identity already registered with a different version')
                return existing
            db.execute('INSERT INTO gap_state VALUES (?,?)', (state.gap_id, raw))
        return state

    def read(self, gap_id):
        with closing(self._connect()) as db:
            row = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (gap_id,)).fetchone()
        if not row:
            raise KeyError(gap_id)
        return _state(row[0])

    def remember_basis(self, state, gap):
        """Keep the exact candidate basis for later independent re-evaluation."""
        raw = _encode(gap)
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS gap_basis (
                gap_id TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(gap_id, revision))''')
            prior = db.execute('SELECT payload FROM gap_basis WHERE gap_id=? AND revision=?',
                               (state.gap_id, state.revision)).fetchone()
            if prior and prior[0] != raw:
                raise GapConflict('Gap basis changed')
            db.execute('INSERT OR IGNORE INTO gap_basis VALUES (?,?,?)', (state.gap_id, state.revision, raw))

    def basis(self, gap_id, revision):
        with closing(self._connect()) as db:
            try:
                row = db.execute('SELECT payload FROM gap_basis WHERE gap_id=? AND revision=?',
                                 (gap_id, revision)).fetchone()
            except sqlite3.OperationalError:
                row = None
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
            if review_event is not None:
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
        return candidate

    def history(self, gap_id):
        """Approval-history entries (GapApprovalEntry) in submission order, pending ones included."""
        if not Path(self.path).exists():
            return []
        with closing(self._connect()) as db:
            try:
                rows = db.execute('SELECT payload,applied,result FROM gap_action WHERE gap_id=? ORDER BY rowid',
                                  (gap_id,)).fetchall()
            except sqlite3.OperationalError:
                rows = []
        entries = []
        for payload, applied, result in rows:
            action, after = json.loads(payload), json.loads(result)
            entries.append(dict(
                kind='GapApprovalEntry', actionId=action['id'], gapRef=action['gapRef'],
                gapRevision=action['gapRevision'], gapDigest=action['gapDigest'], profileId=action['profileId'],
                previousActionId=action['previousActionId'], action=action['action'],
                actorId=action.get('actorId'), applied=bool(applied), reviewAfter=after['review'],
                dispositionAfter=after['disposition'], headAfter=after['head']))
        return entries

    def read_version(self, gap_id, revision):
        with closing(self._connect()) as db:
            row = db.execute('SELECT state FROM gap_version WHERE gap_id=? AND revision=?',
                             (gap_id, revision)).fetchone()
        if not row:
            raise KeyError((gap_id, revision))
        return _state(row[0])

    def submit(self, action, *, verify_review, references, snapshot_id, rechecks, basis=None):
        """Retry identical actions safely. Pending actions can later be reviewed."""
        payload = _encode(action)
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            prior = db.execute('SELECT payload,applied,result FROM gap_action WHERE action_id=?',
                               (action['id'],)).fetchone()
            if prior:
                if prior[0] != payload:
                    raise GapConflict('Action ID reused with different content')
                if prior[1]:
                    current = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (action['gapRef'],)).fetchone()
                    state = _state(current[0]) if current else None
                    if not state or (state.revision, state.digest) != (
                            action['gapRevision'], action['gapDigest']):
                        raise GapConflict('Action belongs to an older gap version')
                    return _state(prior[2]), True
            row = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (action['gapRef'],)).fetchone()
            if not row:
                raise KeyError(action['gapRef'])
            state = _state(row[0])
            result, applied = apply_action(state, action, verify_review=verify_review,
                references=references, snapshot_id=snapshot_id, rechecks=rechecks, basis=basis)
            raw = _encode(asdict(result))
            if prior:
                db.execute('UPDATE gap_action SET applied=?,result=? WHERE action_id=?',
                           (int(applied), raw, action['id']))
            else:
                db.execute('INSERT INTO gap_action VALUES (?,?,?,?,?)',
                           (action['id'], state.gap_id, payload, int(applied), raw))
            if applied:
                db.execute('UPDATE gap_state SET state=? WHERE gap_id=?', (raw, state.gap_id))
        return result, applied
