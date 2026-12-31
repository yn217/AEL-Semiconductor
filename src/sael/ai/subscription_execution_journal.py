"""Local fenced journal for opt-in subscription worker attempts.

An interrupted dispatch is uncertain. It is never automatically repeated.
Raw output remains local and is not an approval or a validated result.
"""
from contextlib import closing
from dataclasses import asdict
import hashlib
import json
import sqlite3
import uuid

from . import subscription_ai_harness as harness
from .ai_task_planner import digest


def _identity(package, profile, policy, manifest):
    body = dict(package)
    package_digest = body.pop('packageDigest', None)
    header = body.get('contractHeader')
    work = {k: body.get(k) for k in ('taskId', 'inputDigest', 'shardDigest', 'passId')}
    if isinstance(header, dict):
        work['scopeDigest'] = header.get('scopeDigest')
    if (not isinstance(package_digest, str) or digest(body) != package_digest
            or not isinstance(body.get('attempt'), str) or not body['attempt'].strip()
            or type(body.get('generation')) is not int or body['generation'] < 1
            or len(work) != 5 or any(not isinstance(v, str) or not v.strip() for v in work.values())):
        raise ValueError('valid package identity required')
    policy_data = {k: sorted(v) if isinstance(v, (set, frozenset)) else v
                   for k, v in asdict(policy).items()}
    return dict(attempt=body['attempt'], generation=body['generation'], packageDigest=package_digest,
                workDigest=digest(work),
                authorizationDigest=digest([profile, policy_data, manifest]))


class SubscriptionJournal:
    """Persist dispatch boundaries and results in a caller-selected local database."""

    @staticmethod
    def work_holds(path, work_digest):
        """Read holds caused by this work without creating or migrating a journal."""
        from pathlib import Path
        path = Path(path)
        if not path.is_file():
            return []
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='provider_holds'").fetchone():
                return []
            has_links = db.execute("SELECT 1 FROM sqlite_master WHERE name='held_dispatches'").fetchone()
            linked = (' OR EXISTS(SELECT 1 FROM held_dispatches d WHERE d.attempt=a.id '
                      'AND d.provider_id=h.provider_id)' if has_links else '')
            rows = db.execute('''SELECT DISTINCT h.provider_id,h.token,h.reason,h.attempt FROM provider_holds h
                JOIN attempts a ON (a.id=h.attempt''' + linked + ''')
                WHERE a.work_digest=? ORDER BY h.provider_id''', (work_digest,)).fetchall()
        return [dict(providerId=p, token=t, reason=r, attempt=a) for p, t, r, a in rows]
    @staticmethod
    def work_history(path, work_digest, limit=20):
        """Read bounded attempt metadata without opening or creating a journal."""
        from pathlib import Path
        path = Path(path)
        if not path.is_file():
            return []
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('invalid history limit')
        uri = path.resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
            rows = db.execute('''SELECT a.id,a.identity,a.state,
                EXISTS(SELECT 1 FROM submissions s WHERE s.attempt=a.id)
                FROM attempts a WHERE a.work_digest=? ORDER BY a.rowid DESC LIMIT ?''',
                              (work_digest, limit)).fetchall()
        return [dict(attempt=ident, generation=json.loads(identity)['generation'],
                     state='submitted' if submitted else state)
                for ident, identity, state, submitted in rows]

    @staticmethod
    def work_history_page(path, work_digest, offset=0, limit=100):
        """Read all attempts in stable newest-first pages without creating a journal."""
        from pathlib import Path
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError('invalid history page')
        path = Path(path)
        if not path.is_file():
            return dict(items=[], total=0, offset=offset, nextOffset=None)
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)) as db:
            total = db.execute('SELECT COUNT(*) FROM attempts WHERE work_digest=?', (work_digest,)).fetchone()[0]
            rows = db.execute('''SELECT a.id,a.identity,a.state,
                EXISTS(SELECT 1 FROM submissions s WHERE s.attempt=a.id)
                FROM attempts a WHERE a.work_digest=? ORDER BY a.rowid DESC LIMIT ? OFFSET ?''',
                              (work_digest, limit, offset)).fetchall()
        items = [dict(attempt=ident, generation=json.loads(identity)['generation'],
                      state='submitted' if submitted else state) for ident, identity, state, submitted in rows]
        return dict(items=items, total=total, offset=offset,
                    nextOffset=offset+limit if offset+limit < total else None)

    def __init__(self, path):
        self.path = str(path)
        with closing(self._connect()) as db, db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS provider_holds (
                    provider_id TEXT PRIMARY KEY, token TEXT NOT NULL,
                    reason TEXT NOT NULL, attempt TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS held_dispatches (
                    attempt TEXT PRIMARY KEY, provider_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS attempts (
                    id TEXT PRIMARY KEY, identity TEXT NOT NULL, state TEXT NOT NULL,
                    token TEXT, raw BLOB, metadata TEXT, retry_of TEXT UNIQUE, work_digest TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS attempts_work ON attempts(work_digest);
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY, attempt TEXT NOT NULL, event TEXT NOT NULL, detail TEXT);
                CREATE TABLE IF NOT EXISTS submissions (
                    attempt TEXT PRIMARY KEY, context TEXT NOT NULL, receipt TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS cancel_requests (
                    attempt TEXT PRIMARY KEY, package_digest TEXT NOT NULL, generation INTEGER NOT NULL,
                    actor TEXT NOT NULL, reason TEXT NOT NULL);
            ''')

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def provider_hold(self, provider_id):
        with closing(self._connect()) as db:
            row = db.execute('SELECT token,reason,attempt FROM provider_holds WHERE provider_id=?',
                             (provider_id,)).fetchone()
        return dict(token=row[0], reason=row[1], attempt=row[2]) if row else None

    def release_provider(self, provider_id, token, *, actor, reason):
        if not all(isinstance(v, str) and v.strip() for v in (provider_id, token, actor, reason)):
            raise ValueError('provider, hold token, actor and reason required')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT attempt FROM provider_holds WHERE provider_id=? AND token=?',
                             (provider_id, token)).fetchone()
            if not row:
                raise ValueError('provider hold changed')
            db.execute('DELETE FROM provider_holds WHERE provider_id=? AND token=?', (provider_id, token))
            self._event(db, row[0], 'provider_released', digest([actor.strip(), reason.strip()]))

    @staticmethod
    def _event(db, attempt, event, detail=None):
        db.execute('INSERT INTO events(attempt,event,detail) VALUES (?,?,?)', (attempt, event, detail))

    @staticmethod
    def _row(db, identity):
        row = db.execute('SELECT identity,state,token,raw,metadata FROM attempts WHERE id=?',
                         (identity['attempt'],)).fetchone()
        if not row or json.loads(row[0]) != identity:
            raise ValueError('unregistered or changed attempt identity')
        return row

    def register(self, package, profile, policy, manifest, *, retry_of=None, authorized=False, reason=None):
        identity = _identity(package, profile, policy, manifest)
        attempt = identity['attempt']
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT identity,retry_of FROM attempts WHERE id=?', (attempt,)).fetchone()
            if existing:
                if json.loads(existing[0]) != identity or existing[1] != retry_of:
                    raise ValueError('attempt identity changed')
                return identity
            latest = db.execute('SELECT id FROM attempts WHERE work_digest=? ORDER BY rowid DESC LIMIT 1',
                                (identity['workDigest'],)).fetchone()
            if latest and retry_of != latest[0]:
                raise ValueError('existing work requires explicit retry of latest attempt')
            if retry_of is not None:
                if authorized is not True or not isinstance(reason, str) or not reason.strip():
                    raise ValueError('explicit retry authorization and reason required')
                old = db.execute('SELECT identity,state FROM attempts WHERE id=?', (retry_of,)).fetchone()
                if not old or old[1] not in ('uncertain', 'failed'):
                    raise ValueError('previous attempt is not eligible for retry')
                if identity['generation'] <= json.loads(old[0])['generation']:
                    raise ValueError('retry requires a newer generation')
                if identity['workDigest'] != json.loads(old[0])['workDigest']:
                    raise ValueError('retry must refer to the same work')
                db.execute("UPDATE attempts SET state='superseded',token=NULL WHERE id=?", (retry_of,))
                self._event(db, retry_of, 'retry_authorized', digest(reason.strip()))
            db.execute('INSERT INTO attempts(id,identity,state,retry_of,work_digest) VALUES (?,?,?,?,?)',
                       (attempt, json.dumps(identity, sort_keys=True), 'pending', retry_of, identity['workDigest']))
            self._event(db, attempt, 'registered', retry_of)
        return identity

    def status(self, attempt):
        with closing(self._connect()) as db:
            row = db.execute('SELECT state,metadata FROM attempts WHERE id=?', (attempt,)).fetchone()
        if not row:
            raise ValueError('unknown attempt')
        return dict(state=row[0], metadata=json.loads(row[1]) if row[1] else None)

    def raw_result(self, attempt):
        with closing(self._connect()) as db:
            row = db.execute('SELECT raw,metadata FROM attempts WHERE id=?', (attempt,)).fetchone()
        if not row or row[0] is None or not row[1]:
            raise ValueError('no stored output')
        metadata = json.loads(row[1])
        if hashlib.sha256(row[0]).hexdigest() != metadata['rawDigest']:
            raise ValueError('stored output digest mismatch')
        return row[0], metadata

    def submission(self, attempt, context):
        with closing(self._connect()) as db:
            row = db.execute('SELECT context,receipt FROM submissions WHERE attempt=?', (attempt,)).fetchone()
        if row is None:
            return None
        if json.loads(row[0]) != context:
            raise ValueError('submission context mismatch')
        return json.loads(row[1])

    def record_submission(self, attempt, context, receipt):
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            prior = db.execute('SELECT context,receipt FROM submissions WHERE attempt=?', (attempt,)).fetchone()
            if prior:
                if json.loads(prior[0]) != context:
                    raise ValueError('submission context mismatch')
                return json.loads(prior[1])
            row = db.execute('SELECT state FROM attempts WHERE id=?', (attempt,)).fetchone()
            if not row or row[0] != 'pending_validation':
                raise ValueError('attempt is not ready for submission')
            db.execute('INSERT INTO submissions VALUES(?,?,?)',
                       (attempt, json.dumps(context, sort_keys=True), json.dumps(receipt, sort_keys=True)))
            db.execute("UPDATE attempts SET state='submitted' WHERE id=?", (attempt,))
            self._event(db, attempt, 'validation_submitted', digest(context))
        return receipt

    def mark_uncertain(self, attempt, *, authorized=False, reason=None):
        if authorized is not True or not isinstance(reason, str) or not reason.strip():
            raise ValueError('explicit recovery authorization and reason required')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            changed = db.execute("UPDATE attempts SET state='uncertain',token=NULL WHERE id=? AND state='running'",
                                 (attempt,)).rowcount
            if changed != 1:
                raise ValueError('attempt is not running')
            self._event(db, attempt, 'recovery_fenced', digest(reason.strip()))

    def request_cancel(self, package, *, actor, reason):
        """Request a stop for this exact running package. This is not stop confirmation."""
        body = dict(package)
        package_digest = body.pop('packageDigest', None)
        if (not package_digest or digest(body) != package_digest or not isinstance(actor, str) or not actor.strip()
                or not isinstance(reason, str) or not reason.strip()):
            raise ValueError('valid package, actor and reason required')
        attempt, generation = body.get('attempt'), body.get('generation')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT identity,state FROM attempts WHERE id=?', (attempt,)).fetchone()
            if not row:
                return False
            identity = json.loads(row[0])
            if (identity['packageDigest'], identity['generation']) != (package_digest, generation):
                raise ValueError('cancellation package changed')
            if row[1] != 'running':
                return False
            changed = db.execute('INSERT OR IGNORE INTO cancel_requests VALUES (?,?,?,?,?)',
                                 (attempt, package_digest, generation, actor.strip(), reason.strip())).rowcount
            if changed:
                self._event(db, attempt, 'cancel_requested', digest([actor.strip(), reason.strip()]))
        return True

    def cancellation_requested(self, attempt, package_digest, generation):
        with closing(self._connect()) as db:
            return bool(db.execute('SELECT 1 FROM cancel_requests WHERE attempt=? AND package_digest=? AND generation=?',
                                   (attempt, package_digest, generation)).fetchone())

    def run(self, package, profile, policy, manifest, launcher, *, lease_current, **limits):
        import time
        identity = _identity(package, profile, policy, manifest)
        attempt = identity['attempt']
        token = uuid.uuid4().hex
        if not lease_current(package):
            raise ValueError('current host lease required')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = self._row(db, identity)
            if row[1] != 'pending':
                raise ValueError('attempt is not pending; inspect or explicitly retry')
            hold = db.execute('SELECT reason FROM provider_holds WHERE provider_id=?',
                              (profile.get('providerId'),)).fetchone()
            if hold:
                db.execute('INSERT OR REPLACE INTO held_dispatches VALUES (?,?)', (attempt, profile['providerId']))
                db.execute("UPDATE attempts SET state='failed',metadata=? WHERE id=?",
                           (json.dumps(dict(failureReason=hold[0])), attempt))
                self._event(db, attempt, 'provider_dispatch_held')
                return dict(state='provider_hold', metadata=dict(failureReason=hold[0]))
            db.execute("UPDATE attempts SET state='running',token=? WHERE id=?", (token, attempt))
            self._event(db, attempt, 'dispatch_boundary', token)

        def current(_):
            with closing(self._connect()) as db:
                row = self._row(db, identity)
                if row[1:3] != ('running', token):
                    return False
                if lease_current(package):
                    return True
                # A task cancellation fences the host lease immediately.
                # Refresh the stop request before the harness handles that fence.
                nonlocal requested
                requested = self.cancellation_requested(attempt, identity['packageDigest'], identity['generation'])
                return False

        external_cancel = limits.pop('cancelled', lambda: False)
        last_check, requested = 0.0, False
        def cancelled():
            nonlocal last_check, requested
            now = time.monotonic()
            if not requested and now - last_check >= .1:
                requested = self.cancellation_requested(attempt, identity['packageDigest'], identity['generation'])
                last_check = now
            return requested or external_cancel()

        try:
            result = harness.execute(package, profile, policy, manifest, launcher, current, cancelled=cancelled, **limits)
            raw = result['raw']
            if (not isinstance(raw, bytes) or result.get('attempt') != attempt
                    or result.get('generation') != identity['generation']
                    or result.get('packageDigest') != identity['packageDigest']
                    or result.get('rawDigest') != hashlib.sha256(raw).hexdigest()):
                raise ValueError('worker result identity or digest mismatch')
            metadata = {k: v for k, v in result.items() if k != 'raw'}
            state = ('failed' if result.get('failureReason') or type(result.get('exitCode')) is not int
                     or result['exitCode'] != 0 else 'pending_validation')
            with closing(self._connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                stop_requested = db.execute('SELECT 1 FROM cancel_requests WHERE attempt=? AND package_digest=? AND generation=?',
                                            (attempt, identity['packageDigest'], identity['generation'])).fetchone()
                stopped = result.get('failureReason') == 'USER_CANCELLED'
                if self._row(db, identity)[1:3] != ('running', token) or (not lease_current(package) and not (stopped and stop_requested)):
                    raise ValueError('stale worker result')
                if stop_requested or stopped:
                    db.execute("UPDATE attempts SET state='cancelled',raw=NULL,metadata=NULL WHERE id=?", (attempt,))
                    self._event(db, attempt, 'cancel_confirmed' if stopped else 'cancel_after_exit')
                    return dict(state='cancelled', metadata=None)
                db.execute('UPDATE attempts SET state=?,raw=?,metadata=? WHERE id=?',
                           (state, raw, json.dumps(metadata, sort_keys=True), attempt))
                if result.get('failureReason') in ('QUOTA_EXHAUSTED', 'RATE_LIMIT'):
                    provider_id = profile.get('providerId')
                    if not isinstance(provider_id, str) or not provider_id.strip():
                        raise ValueError('provider identity required for hold')
                    db.execute('INSERT OR REPLACE INTO provider_holds VALUES (?,?,?,?)',
                               (provider_id, uuid.uuid4().hex, result['failureReason'], attempt))
                    self._event(db, attempt, 'provider_held', result['failureReason'])
                self._event(db, attempt, 'output_staged', metadata['rawDigest'])
            return self.status(attempt)
        except BaseException:
            with closing(self._connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                changed = db.execute("UPDATE attempts SET state='uncertain',token=NULL WHERE id=? AND state='running' AND token=?",
                                     (attempt, token)).rowcount
                if changed:
                    self._event(db, attempt, 'dispatch_uncertain')
            raise
