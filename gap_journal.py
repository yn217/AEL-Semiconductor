"""Local candidate GapAction journal. Approval authority is supplied by Core.

This store does not publish source edits or grant reviews. All head changes
and journal entries are committed in the same SQLite transaction.
"""
from contextlib import closing
from dataclasses import asdict
import json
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

    def submit(self, action, *, verify_review, references, snapshot_id, rechecks):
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
                    return _state(prior[2]), True
            row = db.execute('SELECT state FROM gap_state WHERE gap_id=?', (action['gapRef'],)).fetchone()
            if not row:
                raise KeyError(action['gapRef'])
            state = _state(row[0])
            result, applied = apply_action(state, action, verify_review=verify_review,
                references=references, snapshot_id=snapshot_id, rechecks=rechecks)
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
