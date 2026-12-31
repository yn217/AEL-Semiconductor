"""Spike: durable exploration queue over the CANDIDATE DDL db/combination-work-state-candidate.sql.

D16 / docs/35 §7, §10 (EXP-D03, D04, D07). The DDL is a candidate and has not been adopted, so this
module is a library for checking that the candidate behaves as the spec requires. It is not wired to
the Core, the API or any real project database, and it takes caller-supplied timestamps (UTC ISO
strings) so behaviour is deterministic. Nothing here evaluates, approves or reviews a target.
"""

from sael.project.resources import RESOURCE_ROOT
from pathlib import Path
from contextlib import closing
from functools import lru_cache
import json
import re
import sqlite3

DDL = (RESOURCE_ROOT / 'contracts') / 'db' / 'combination-work-state-candidate.sql'
FINAL = ('proposed', 'needs_review', 'blocked', 'failed')
DONE = ('proposed', 'needs_review', 'reviewed')
BAD = ('blocked', 'failed', 'canceled')
UTC = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ')  # one strict form, so string order is time order
ITEM_STATES = ('queued', 'running', 'proposed', 'needs_review', 'blocked', 'failed', 'canceled', 'stale', 'reviewed')
_PROGRESS_SQL = ('SELECT ' + ','.join(f"SUM(status='{s}') AS n_{s}" for s in ITEM_STATES) + ',' +
                 ','.join(f"SUM(status='{s}' AND evaluation_status<>'valid') AS invalid_{s}" for s in DONE) +
                 ",SUM(attempts>0) AS started,SUM(status='queued' AND attempts=0) AS waiting "
                 'FROM exploration_item WHERE run_id=?')


class QueueError(Exception):
    """A request that must not change state (stale cursor, lost lease, unknown run)."""


def _schema_signature(conn):
    return (conn.execute('PRAGMA user_version').fetchone()[0],
            tuple(tuple(row) for row in conn.execute(
                "SELECT type,name,tbl_name,sql FROM sqlite_schema "
                "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name")))


@lru_cache(maxsize=1)
def _queue_signature():
    with closing(sqlite3.connect(':memory:')) as db:
        db.executescript(DDL.read_text(encoding='utf-8'))
        return _schema_signature(db)


def open_queue(path=':memory:'):
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA foreign_keys = ON')
        signature = _schema_signature(conn)
        if signature == (0, ()):
            conn.executescript(DDL.read_text(encoding='utf-8'))
            signature = _schema_signature(conn)
        if signature != _queue_signature():
            raise QueueError('Unknown exploration queue schema; migration required')
    except BaseException:
        conn.close()
        raise
    return conn


def _decimal(value, name):
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or (len(value) > 1 and value[0] == '0'):
        raise QueueError(f'{name} must be a canonical decimal string')
    return value


def _decimal_key(value):
    return len(value), value


def _increment_decimal(value):
    digits = list(value)
    i = len(digits) - 1
    while i >= 0 and digits[i] == '9':
        digits[i] = '0'
        i -= 1
    if i < 0:
        digits.insert(0, '1')
    else:
        digits[i] = chr(ord(digits[i]) + 1)
    return ''.join(digits)


def _subtract_decimal(left, right):
    if _decimal_key(left) < _decimal_key(right):
        raise QueueError('Cursor exceeds total')
    result, borrow = [], 0
    for i in range(1, len(left) + 1):
        digit = ord(left[-i]) - 48 - borrow - (ord(right[-i]) - 48 if i <= len(right) else 0)
        borrow = int(digit < 0)
        result.append(chr(48 + digit + 10 * borrow))
    return ''.join(reversed(result)).lstrip('0') or '0'


def _utc(value, name):
    if not isinstance(value, str) or not UTC.fullmatch(value):
        raise QueueError(f'{name} must be YYYY-MM-DDTHH:MM:SSZ (UTC)')
    return value


def _begin(conn):
    # Queue operations can be called within a request transaction.
    nested = conn.in_transaction
    conn.execute('SAVEPOINT queue_step' if nested else 'BEGIN IMMEDIATE')
    return nested


def _commit(conn, nested):
    conn.execute('RELEASE SAVEPOINT queue_step' if nested else 'COMMIT')


def _rollback(conn, nested):
    if nested:
        conn.execute('ROLLBACK TO SAVEPOINT queue_step')
        conn.execute('RELEASE SAVEPOINT queue_step')
    else:
        conn.execute('ROLLBACK')


def create_run(conn, run, now):
    _utc(now, 'now')
    conn.execute('INSERT INTO exploration_run(run_id,project_id,snapshot_id,profile_id,plan_id,plan_revision,'
                 'input_digest,run_revision,state,total,next_ordinal,exhausted,budget,frozen_input_json,created_at,updated_at)'
                 " VALUES(?,?,?,?,?,?,?,1,'queued',?,'0',0,?,'{}',?,?)",
                 (run['runId'], run['projectId'], run['snapshotId'], run['profileId'], run['planId'],
                  run['planRevision'], run['inputDigest'], run.get('total'), run.get('budget', '1000000'), now, now))


def save_page(conn, run_id, expected_next, items, next_ordinal, exhausted, now, fail_after_items=False):
    """Register one page of targets and advance the cursor in ONE transaction.

    A cursor that is not the stored one is refused (a stale or replayed page). Re-registering a
    target_key is skipped, so a retried page leaves one row per target. Any failure rolls the
    cursor back, so the next attempt restarts from the same ordinal with no hole.
    """
    _decimal(expected_next, 'expected cursor')
    _decimal(next_ordinal, 'next cursor')
    _utc(now, 'now')
    if type(exhausted) is not bool:
        raise QueueError('Exhausted must be a boolean')
    # Validation and insertion both traverse the page; preserve one-shot iterators.
    items = tuple(items)
    # The page is exactly the ordinals the cursor passes over, in order, once each.
    cursor = expected_next
    for ordinal, _ in items:
        if _decimal(ordinal, 'ordinal') != cursor:
            raise QueueError('Items must be exactly the ordinals from the cursor to the next cursor')
        cursor = _increment_decimal(cursor)
    if cursor != next_ordinal:
        raise QueueError('Items must be exactly the ordinals from the cursor to the next cursor')
    if len({key for _, key in items}) != len(items):
        raise QueueError('Duplicate target in one page')
    nested = _begin(conn)
    try:
        run = conn.execute('SELECT next_ordinal, exhausted, state, total FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        if run is None:
            raise QueueError('Unknown run')
        if run['next_ordinal'] != expected_next or run['exhausted'] or run['state'] not in ('queued', 'running', 'partial'):
            raise QueueError('Cursor is not the stored cursor')
        if run['total'] is not None and _decimal_key(next_ordinal) > _decimal_key(run['total']):
            raise QueueError('Cursor would pass the known total')
        if exhausted and run['total'] is not None and next_ordinal != run['total']:
            raise QueueError('Cannot exhaust a run before registering its known total')
        added = 0
        for ordinal, target_key in items:
            _decimal(ordinal, 'ordinal')
            existing = conn.execute('SELECT ordinal FROM exploration_item WHERE run_id=? AND target_key=?',
                                    (run_id, target_key)).fetchone()
            if existing is not None:
                if existing['ordinal'] != ordinal:
                    raise QueueError('Target already registered at another ordinal')
                continue
            conn.execute("INSERT INTO exploration_item(run_id,target_key,ordinal,status,revision,attempts,evaluation_status,"
                         "diagnostic_json) VALUES(?,?,?,'queued',1,0,'not_evaluated','[]')", (run_id, target_key, ordinal))
            added += 1
        if fail_after_items:
            raise RuntimeError('injected failure after the items were written')
        conn.execute("UPDATE exploration_run SET next_ordinal=?, exhausted=?, run_revision=run_revision+1, updated_at=?,"
                     " state=CASE WHEN state IN ('queued','partial') THEN 'running' ELSE state END WHERE run_id=?",
                     (next_ordinal, int(bool(exhausted)), now, run_id))
        _commit(conn, nested)
        return added
    except BaseException:
        _rollback(conn, nested)
        raise


def _recover_expired(conn, run_id, now):
    """Recover leases inside the caller's transaction, including a drain pause."""
    conn.execute("UPDATE exploration_attempt SET ended_at=?, result='expired' WHERE ended_at IS NULL AND run_id=? AND "
                 "(run_id,target_key,lease_token) IN (SELECT run_id,target_key,lease_token FROM exploration_item "
                 "WHERE run_id=? AND status='running' AND lease_until<=?)", (now, run_id, run_id, now))
    changed = conn.execute("UPDATE exploration_item SET status='queued', lease_token=NULL, lease_until=NULL "
                           "WHERE run_id=? AND status='running' AND lease_until<=?", (run_id, now)).rowcount
    conn.execute("UPDATE exploration_run SET state='paused', updated_at=? WHERE run_id=? AND state='pausing' "
                 "AND NOT EXISTS (SELECT 1 FROM exploration_item WHERE run_id=? AND status='running')",
                 (now, run_id, run_id))
    return changed


def recover_expired_leases(conn, run_id, now):
    """Recover after a worker crash without dispatching or resuming the run."""
    _utc(now, 'now')
    nested = _begin(conn)
    try:
        if not conn.execute('SELECT 1 FROM exploration_run WHERE run_id=?', (run_id,)).fetchone():
            raise QueueError('Unknown run')
        changed = _recover_expired(conn, run_id, now)
        _commit(conn, nested)
        return changed
    except BaseException:
        _rollback(conn, nested)
        raise


def acquire(conn, run_id, token, now, lease_until):
    """Take the lowest queued ordinal. Expired leases are returned to the queue first."""
    _utc(now, 'now')
    _utc(lease_until, 'lease_until')
    if lease_until <= now or not isinstance(token, str) or not token:
        raise QueueError('Lease must end after it starts and carry a token')
    nested = _begin(conn)
    try:
        if conn.execute('SELECT 1 FROM exploration_attempt WHERE run_id=? AND lease_token=?', (run_id, token)).fetchone():
            raise QueueError('Lease token was already used in this run')
        _recover_expired(conn, run_id, now)
        run = conn.execute('SELECT budget, state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        if run is None:
            raise QueueError('Unknown run')
        refused = run['state'] in ('pausing', 'paused', 'canceling', 'canceled', 'stale', 'failed')
        budget = run['budget']
        started = conn.execute('SELECT COUNT(*) FROM exploration_item WHERE run_id=? AND attempts>0', (run_id,)).fetchone()[0]
        # maxCases-style budget: it caps how many DIFFERENT targets are started, not the denominator. Re-running an
        # already started target (expiry, retry) does not spend more of it.
        row = conn.execute("SELECT target_key, ordinal, attempts FROM exploration_item i WHERE run_id=? AND status='queued' "
                           'AND (attempts>0 OR ?) '
                           'AND NOT EXISTS (SELECT 1 FROM exploration_dependency d JOIN exploration_item p ON p.run_id=d.run_id '
                           'AND p.target_key=d.depends_on WHERE d.run_id=i.run_id AND d.target_key=i.target_key '
                           "AND (p.status NOT IN ('proposed','needs_review','reviewed') OR p.evaluation_status<>'valid')) "
                           'ORDER BY length(ordinal), ordinal LIMIT 1',
                           (run_id, _decimal_key(str(started)) < _decimal_key(budget))).fetchone()
        if row is None:
            _commit(conn, nested)
            return None
        if refused:
            raise QueueError('Run does not accept new work in state ' + run['state'])
        attempt = row['attempts'] + 1
        conn.execute("UPDATE exploration_item SET status='running', attempts=?, lease_token=?, lease_until=? "
                     'WHERE run_id=? AND target_key=?', (attempt, token, lease_until, run_id, row['target_key']))
        conn.execute('INSERT INTO exploration_attempt(run_id,target_key,attempt_no,lease_token,started_at) VALUES(?,?,?,?,?)',
                     (run_id, row['target_key'], attempt, token, now))
        _commit(conn, nested)
        return dict(targetKey=row['target_key'], ordinal=row['ordinal'], attempt=attempt, leaseToken=token)
    except BaseException:
        _rollback(conn, nested)
        raise


def commit_item(conn, run_id, target_key, token, status, now, output_json=None, detail_json=None, *, validated_context=None):
    """Record a worker's result. Refused unless the caller holds the live lease for the target.

    detail_json is kept on the attempt row, so reasons survive a later retry that clears the item output.
    """
    if status not in FINAL:
        raise QueueError('Invalid result status')
    _utc(now, 'now')
    for name, text in (('output_json', output_json), ('detail_json', detail_json)):
        if text is not None:
            try:
                json.loads(text)
            except (TypeError, ValueError):
                raise QueueError(f'{name} must be valid JSON') from None
    nested = _begin(conn)
    try:
        row = conn.execute('SELECT status, lease_token, lease_until FROM exploration_item WHERE run_id=? AND target_key=?',
                           (run_id, target_key)).fetchone()
        if row is None or row['status'] != 'running' or row['lease_token'] != token or row['lease_until'] <= now:
            raise QueueError('Lease is not held')  # lost, replaced or expired: late commits change nothing
        evaluation = 'failed' if status == 'failed' else 'unknown'
        if status in DONE and validated_context is not None:
            run = conn.execute('SELECT snapshot_id,profile_id,input_digest FROM exploration_run WHERE run_id=?',
                               (run_id,)).fetchone()
            expected = (run['snapshot_id'], run['profile_id'], run['input_digest'], target_key)
            try:
                output, detail = json.loads(output_json), json.loads(detail_json)
                records = output['records']
                ref = detail['outputRef']
                checks = ('sideEffect', 'retention', 'conditionInversion')
                valid = (tuple(validated_context) == expected
                         and (output['snapshotId'], output['profileId'], output['inputDigest']) == expected[:3]
                         and (ref['runId'], ref['targetKey']) == (run_id, target_key)
                         and isinstance(records, list) and bool(records)
                         and all(isinstance(r.get('candidate'), dict)
                                 and isinstance(r.get('independent'), dict)
                                 and isinstance(r['independent'].get('reviewer'), str)
                                 and r['independent']['reviewer'].strip()
                                 and isinstance(r['independent'].get('generator'), str)
                                 and r['independent']['generator'].strip()
                                 and r['independent'].get('reviewer') != r['independent'].get('generator')
                                 and all(r['independent'].get('checks', {}).get(k) is True for k in checks)
                                 for r in records))
            except (TypeError, ValueError, KeyError, AttributeError):
                valid = False
            if not valid:
                raise QueueError('Invalid validated evaluation context')
            evaluation = 'valid'
        conn.execute('UPDATE exploration_item SET status=?, lease_token=NULL, lease_until=NULL, output_json=?, '
                     'evaluation_status=? WHERE run_id=? AND target_key=?',
                     (status, output_json, evaluation, run_id, target_key))
        conn.execute('UPDATE exploration_attempt SET ended_at=?, result=?, detail_json=? WHERE run_id=? AND lease_token=?',
                     (now, status, detail_json, run_id, token))
        _propagate_blocks(conn, run_id)
        conn.execute("UPDATE exploration_run SET state='paused', updated_at=? WHERE run_id=? AND state='pausing' "
                     "AND NOT EXISTS (SELECT 1 FROM exploration_item WHERE run_id=? AND status='running')", (now, run_id, run_id))
        _commit(conn, nested)
    except BaseException:
        _rollback(conn, nested)
        raise


def pause(conn, run_id, now):
    """Stop handing out new work. A live lease may still commit; the run is `paused` once none is left."""
    _utc(now, 'now')
    nested = _begin(conn)
    try:
        run = conn.execute('SELECT state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        if run is None:
            raise QueueError('Unknown run')
        if run['state'] not in ('queued', 'running', 'pausing', 'paused'):
            raise QueueError('Only a queued or running run can be paused')
        _recover_expired(conn, run_id, now)
        leased = conn.execute("SELECT 1 FROM exploration_item WHERE run_id=? AND status='running'", (run_id,)).fetchone()
        state = 'pausing' if leased else 'paused'
        conn.execute('UPDATE exploration_run SET state=?, run_revision=run_revision+1, updated_at=? WHERE run_id=?',
                     (state, now, run_id))
        _commit(conn, nested)
        return state
    except BaseException:
        _rollback(conn, nested)
        raise


def resume(conn, run_id, now):
    _utc(now, 'now')
    nested = _begin(conn)
    try:
        run = conn.execute('SELECT state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        if run is None:
            raise QueueError('Unknown run')
        if run['state'] not in ('pausing', 'paused', 'partial'):
            raise QueueError('Only a paused run can be resumed')
        _recover_expired(conn, run_id, now)
        conn.execute("UPDATE exploration_run SET state='running', run_revision=run_revision+1, updated_at=? WHERE run_id=?",
                     (now, run_id))
        _commit(conn, nested)
        return 'running'
    except BaseException:
        _rollback(conn, nested)
        raise


def _propagate_blocks(conn, run_id):
    """Queued items that depend (directly or through others) on a blocked/failed/canceled item become blocked.
    Items with no such dependency are untouched, so independent work continues."""
    while True:
        rows = conn.execute(
            "SELECT i.target_key, json_group_array(p.target_key) AS causes FROM exploration_item i "
            'JOIN exploration_dependency d ON d.run_id=i.run_id AND d.target_key=i.target_key '
            'JOIN exploration_item p ON p.run_id=d.run_id AND p.target_key=d.depends_on '
            "WHERE i.run_id=? AND i.status='queued' AND p.status IN ('blocked','failed','canceled') GROUP BY i.target_key",
            (run_id,)).fetchall()
        if not rows:
            return
        for row in rows:
            conn.execute("UPDATE exploration_item SET status='blocked', evaluation_status='unknown', diagnostic_json=? "
                         'WHERE run_id=? AND target_key=?',
                         (json.dumps({'blockedBy': sorted(json.loads(row['causes']))}), run_id, row['target_key']))


def add_dependency(conn, run_id, target_key, depends_on):
    """Register that target_key needs depends_on first. Unknown targets, self edges and cycles are refused."""
    nested = _begin(conn)
    try:
        for key in (target_key, depends_on):
            if conn.execute('SELECT 1 FROM exploration_item WHERE run_id=? AND target_key=?', (run_id, key)).fetchone() is None:
                raise QueueError('Unknown target')
        if target_key == depends_on:
            raise QueueError('A target cannot depend on itself')
        stack, seen = [depends_on], set()
        while stack:                                   # does depends_on already (transitively) need target_key?
            node = stack.pop()
            if node == target_key:
                raise QueueError('Dependency cycle')
            if node not in seen:
                seen.add(node)
                stack.extend(r[0] for r in conn.execute(
                    'SELECT depends_on FROM exploration_dependency WHERE run_id=? AND target_key=?', (run_id, node)))
        conn.execute('INSERT OR IGNORE INTO exploration_dependency(run_id,target_key,depends_on) VALUES(?,?,?)',
                     (run_id, target_key, depends_on))
        _propagate_blocks(conn, run_id)
        _commit(conn, nested)
    except BaseException:
        _rollback(conn, nested)
        raise


def finalize(conn, run_id, now, budget_stopped=False):
    """Set the run to `completed` only when the whole known set is enumerated and every item is finished
    (proposed / needs_review / reviewed). Anything else - a budget stop, an unfinished enumeration, an unknown
    total, a blocked / failed / queued / stale item - is `partial`. Stale and canceled runs are left alone."""
    if type(budget_stopped) is not bool:
        raise QueueError('budget_stopped must be a boolean')
    _utc(now, 'now')
    nested = _begin(conn)
    try:
        run = conn.execute('SELECT state, total, next_ordinal, exhausted FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        if run is None:
            raise QueueError('Unknown run')
        if run['state'] in ('stale', 'canceled', 'paused', 'pausing'):
            _commit(conn, nested)
            return run['state']
        counts = {r['status']: r['n'] for r in conn.execute(
            'SELECT status, COUNT(*) n FROM exploration_item WHERE run_id=? GROUP BY status', (run_id,))}
        enumerated = bool(run['exhausted']) and run['total'] is not None and run['next_ordinal'] == run['total'] \
            and str(sum(counts.values())) == run['total']
        invalid = conn.execute("SELECT COUNT(*) FROM exploration_item WHERE run_id=? AND evaluation_status<>'valid'",
                               (run_id,)).fetchone()[0]
        finished = enumerated and not budget_stopped and not invalid and counts and all(status in DONE for status in counts)
        state = 'completed' if finished else 'partial'
        conn.execute('UPDATE exploration_run SET state=?, updated_at=? WHERE run_id=?', (state, now, run_id))
        _commit(conn, nested)
        return state
    except BaseException:
        _rollback(conn, nested)
        raise


def submit_request(conn, project_id, request_id, request_digest, run_id, make_response):
    """Idempotent request receipt (work_request).

    The callback may change this queue through the same connection. Its changes and
    the receipt commit together. Callbacks must not perform external side effects.
    Concurrent callers wait for the write transaction before checking the receipt.
    """
    for name, value in (('project_id', project_id), ('request_id', request_id), ('request_digest', request_digest)):
        if not isinstance(value, str) or not value:
            raise QueueError(name + ' must be a non-empty string')

    missing = object()

    def lookup():
        run = conn.execute('SELECT project_id FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        if run is None or run['project_id'] != project_id:
            raise QueueError('Unknown run for this project')
        row = conn.execute('SELECT request_digest, run_id, response_json FROM work_request WHERE project_id=? AND request_id=?',
                           (project_id, request_id)).fetchone()
        if row is None:
            return missing
        if row['request_digest'] != request_digest or row['run_id'] != run_id:
            raise QueueError('Request id was already used with different content')
        return json.loads(row['response_json'])

    nested = _begin(conn)
    try:
        stored = lookup()
        if stored is missing:
            response = make_response()
            try:
                response_json = json.dumps(response, sort_keys=True, allow_nan=False)
            except (TypeError, ValueError) as error:
                raise QueueError('Response is not serialisable') from error
            # A nested call on this connection may already have stored the receipt.
            stored = lookup()
        if stored is missing:
            conn.execute('INSERT INTO work_request(project_id,request_id,request_digest,run_id,response_json) VALUES(?,?,?,?,?)',
                         (project_id, request_id, request_digest, run_id, response_json))
            stored = json.loads(response_json)
        _commit(conn, nested)
        return stored
    except BaseException:
        _rollback(conn, nested)
        raise


def mark_stale(conn, run_id, current_input_digest, now):
    """The input version changed: the run and every item that is not already stale become stale, atomically.

    Nothing is deleted (past results stay readable as stale). A running item loses its lease and its open
    attempt is closed as `stale`, so a late commit from that worker is refused. An unchanged digest is a no-op.
    """
    _utc(now, 'now')
    if not isinstance(current_input_digest, str) or not current_input_digest:
        raise QueueError('input digest required')
    nested = _begin(conn)
    try:
        run = conn.execute('SELECT input_digest, state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        if run is None:
            raise QueueError('Unknown run')
        if run['input_digest'] == current_input_digest or run['state'] == 'stale':   # nothing new to invalidate
            _commit(conn, nested)
            return 0
        conn.execute("UPDATE exploration_attempt SET ended_at=?, result='stale' WHERE run_id=? AND ended_at IS NULL", (now, run_id))
        cursor = conn.execute("UPDATE exploration_item SET status='stale', lease_token=NULL, lease_until=NULL, revision=revision+1 "
                              "WHERE run_id=? AND status<>'stale'", (run_id,))
        conn.execute("UPDATE exploration_run SET state='stale', run_revision=run_revision+1, updated_at=? WHERE run_id=?", (now, run_id))
        _commit(conn, nested)
        return cursor.rowcount
    except BaseException:
        _rollback(conn, nested)
        raise


def stale_items(conn, run_id, target_keys, now):
    """Persist a re-evaluation diff: only the listed items become stale; the others and their results are untouched.

    Dependents are invalidated too. A leased item loses its lease and its open attempt is closed as `stale`.
    A completed run becomes `partial`.
    Unknown or already-stale keys are not counted, and nothing is deleted.
    """
    _utc(now, 'now')
    keys = sorted(set(target_keys))
    if not all(isinstance(k, str) and k for k in keys):
        raise QueueError('target keys must be non-empty strings')
    nested = _begin(conn)
    try:
        run = conn.execute('SELECT state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        if run is None:
            raise QueueError('Unknown run')
        affected = set(keys)
        frontier = list(keys)
        while frontier:
            key = frontier.pop()
            for row in conn.execute('SELECT target_key FROM exploration_dependency WHERE run_id=? AND depends_on=?', (run_id, key)):
                if row['target_key'] not in affected:
                    affected.add(row['target_key'])
                    frontier.append(row['target_key'])
        changed = 0
        for key in sorted(affected):
            conn.execute("UPDATE exploration_attempt SET ended_at=?, result='stale' WHERE run_id=? AND target_key=? AND ended_at IS NULL", (now, run_id, key))
            changed += conn.execute("UPDATE exploration_item SET status='stale', lease_token=NULL, lease_until=NULL, revision=revision+1 "
                                    "WHERE run_id=? AND target_key=? AND status<>'stale'", (run_id, key)).rowcount
        if changed and run['state'] in ('completed', 'queued', 'running'):
            conn.execute("UPDATE exploration_run SET state=CASE WHEN state='completed' THEN 'partial' ELSE state END, "
                         "run_revision=run_revision+1, updated_at=? WHERE run_id=?", (now, run_id))
        _commit(conn, nested)
        return changed
    except BaseException:
        _rollback(conn, nested)
        raise


def retry(conn, run_id, target_key, now):
    """Explicit retry of a blocked / failed / canceled item. Stale items cannot be retried: their input changed."""
    _utc(now, 'now')
    nested = _begin(conn)
    try:
        run = conn.execute('SELECT state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        row = conn.execute('SELECT status, evaluation_status FROM exploration_item WHERE run_id=? AND target_key=?', (run_id, target_key)).fetchone()
        if run is None or row is None:
            raise QueueError('Unknown run or target')
        retryable = row['status'] in ('blocked', 'failed', 'canceled') or (row['status'] in DONE and row['evaluation_status'] != 'valid')
        if run['state'] in ('stale', 'canceled') or not retryable:
            raise QueueError('Only a blocked, failed or canceled item of a live run can be retried')
        conn.execute("UPDATE exploration_item SET status='queued', revision=revision+1, output_json=NULL, "
                     "evaluation_status='not_evaluated', diagnostic_json='{}' WHERE run_id=? AND target_key=?", (run_id, target_key))
        if run['state'] == 'completed':           # a re-queued item means the run is no longer complete
            conn.execute("UPDATE exploration_run SET state='partial', updated_at=? WHERE run_id=?", (now, run_id))
        _propagate_blocks(conn, run_id)           # still-failed dependencies re-block it at once, with a reason
        _commit(conn, nested)
    except BaseException:
        _rollback(conn, nested)
        raise


def approve(conn, run_id, target_key, now):
    """Human approval: a proposed or needs_review item becomes reviewed. Nothing else changes."""
    _utc(now, 'now')
    nested = _begin(conn)
    try:
        run = conn.execute('SELECT state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        row = conn.execute('SELECT status, evaluation_status FROM exploration_item WHERE run_id=? AND target_key=?', (run_id, target_key)).fetchone()
        if run is None or row is None:
            raise QueueError('Unknown run or target')
        if run['state'] in ('stale', 'canceled') or row['status'] not in ('proposed', 'needs_review') or row['evaluation_status'] != 'valid':
            raise QueueError('Only a proposed or needs_review item of a live run can be approved')
        conn.execute("UPDATE exploration_item SET status='reviewed', revision=revision+1 WHERE run_id=? AND target_key=?",
                     (run_id, target_key))
        conn.execute('UPDATE exploration_run SET run_revision=run_revision+1, updated_at=? WHERE run_id=?', (now, run_id))
        _commit(conn, nested)
    except BaseException:
        _rollback(conn, nested)
        raise


def cancel(conn, run_id, target_key, now):
    """Cancel a running item: its lease ends and its open attempt is closed as canceled. Queued items are refused."""
    _utc(now, 'now')
    nested = _begin(conn)
    try:
        run = conn.execute('SELECT state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        row = conn.execute('SELECT status FROM exploration_item WHERE run_id=? AND target_key=?', (run_id, target_key)).fetchone()
        if run is None or row is None:
            raise QueueError('Unknown run or target')
        if run['state'] in ('stale', 'canceled') or row['status'] != 'running':
            raise QueueError('Only a running item of a live run can be canceled')
        conn.execute("UPDATE exploration_attempt SET ended_at=?, result='canceled' WHERE run_id=? AND target_key=? "
                     "AND ended_at IS NULL", (now, run_id, target_key))
        conn.execute("UPDATE exploration_item SET status='canceled', lease_token=NULL, lease_until=NULL, revision=revision+1 "
                     'WHERE run_id=? AND target_key=?', (run_id, target_key))
        _propagate_blocks(conn, run_id)
        conn.execute("UPDATE exploration_run SET state='paused', updated_at=? WHERE run_id=? AND state='pausing' "
                     "AND NOT EXISTS (SELECT 1 FROM exploration_item WHERE run_id=? AND status='running')", (now, run_id, run_id))
        conn.execute('UPDATE exploration_run SET run_revision=run_revision+1, updated_at=? WHERE run_id=?', (now, run_id))
        _commit(conn, nested)
    except BaseException:
        _rollback(conn, nested)
        raise


def progress(conn, run_id, *, include_completion=False):
    run = conn.execute('SELECT total, next_ordinal, exhausted, budget FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
    if run is None:
        raise QueueError('Unknown run')
    # Conditional aggregation avoids sorting or materializing one row per
    # candidate. The result is a single row regardless of run size.
    # A single run can be scanned sequentially. The ready index otherwise
    # visits the table in status order, which causes random reads for the
    # non-indexed attempt and evaluation columns. With multiple runs retain
    # the run_id index to avoid scanning unrelated candidates.
    other_run = conn.execute('SELECT 1 FROM exploration_run WHERE run_id<>? LIMIT 1', (run_id,)).fetchone()
    sql = _PROGRESS_SQL if other_run else _PROGRESS_SQL.replace('FROM exploration_item WHERE', 'FROM exploration_item NOT INDEXED WHERE')
    row = conn.execute(sql, (run_id,)).fetchone()
    counts = {s: row['n_' + s] for s in ITEM_STATES if row['n_' + s]}
    completion_counts = dict(counts)
    if include_completion:
        for status in DONE:
            invalid = row['invalid_' + status] or 0
            if invalid:
                completion_counts[status] -= invalid
                if not completion_counts[status]:
                    del completion_counts[status]
                completion_counts['unknown'] = completion_counts.get('unknown', 0) + invalid
    started, waiting = row['started'] or 0, row['waiting'] or 0
    total = run['total']
    budget = run['budget']
    result = dict(total=total, enumerated=run['next_ordinal'], exhausted=bool(run['exhausted']), items=counts,
                  budget=budget, started=started, budgetExhausted=_decimal_key(str(started)) >= _decimal_key(budget) and waiting > 0,
                  remaining=None if total is None else _subtract_decimal(total, run['next_ordinal']))
    if include_completion:
        result['completionCounts'] = completion_counts
    return result
