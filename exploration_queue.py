"""Spike: durable exploration queue over the CANDIDATE DDL db/combination-work-state-candidate.sql.

D16 / docs/35 §7, §10 (EXP-D03, D04, D07). The DDL is a candidate and has not been adopted, so this
module is a library for checking that the candidate behaves as the spec requires. It is not wired to
the Core, the API or any real project database, and it takes caller-supplied timestamps (UTC ISO
strings) so behaviour is deterministic. Nothing here evaluates, approves or reviews a target.
"""
from pathlib import Path
import sqlite3

DDL = Path(__file__).with_name('db') / 'combination-work-state-candidate.sql'
FINAL = ('proposed', 'needs_review', 'blocked', 'failed')


class QueueError(Exception):
    """A request that must not change state (stale cursor, lost lease, unknown run)."""


def open_queue(path=':memory:'):
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    if conn.execute('PRAGMA user_version').fetchone()[0] == 0:
        conn.executescript(DDL.read_text(encoding='utf-8'))
    return conn


def _decimal(value, name):
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or (len(value) > 1 and value[0] == '0'):
        raise QueueError(f'{name} must be a canonical decimal string')
    return value


def create_run(conn, run, now):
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
    conn.execute('BEGIN IMMEDIATE')
    try:
        run = conn.execute('SELECT next_ordinal, exhausted, state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
        if run is None:
            raise QueueError('Unknown run')
        if run['next_ordinal'] != expected_next or run['exhausted'] or run['state'] in ('canceled', 'stale', 'completed'):
            raise QueueError('Cursor is not the stored cursor')
        if int(next_ordinal) < int(expected_next) or int(next_ordinal) - int(expected_next) != len(items):
            raise QueueError('Page does not cover the cursor advance')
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
                     " state=CASE WHEN state='queued' THEN 'running' ELSE state END WHERE run_id=?",
                     (next_ordinal, int(bool(exhausted)), now, run_id))
        conn.execute('COMMIT')
        return added
    except BaseException:
        conn.execute('ROLLBACK')
        raise


def acquire(conn, run_id, token, now, lease_until):
    """Take the lowest queued ordinal. Expired leases are returned to the queue first."""
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute("UPDATE exploration_item SET status='queued', lease_token=NULL, lease_until=NULL "
                     "WHERE run_id=? AND status='running' AND lease_until<?", (run_id, now))
        row = conn.execute("SELECT target_key, ordinal, attempts FROM exploration_item WHERE run_id=? AND status='queued' "
                           'ORDER BY length(ordinal), ordinal LIMIT 1', (run_id,)).fetchone()
        if row is None:
            conn.execute('COMMIT')
            return None
        attempt = row['attempts'] + 1
        conn.execute("UPDATE exploration_item SET status='running', attempts=?, lease_token=?, lease_until=? "
                     'WHERE run_id=? AND target_key=?', (attempt, token, lease_until, run_id, row['target_key']))
        conn.execute('INSERT INTO exploration_attempt(run_id,target_key,attempt_no,lease_token,started_at) VALUES(?,?,?,?,?)',
                     (run_id, row['target_key'], attempt, token, now))
        conn.execute('COMMIT')
        return dict(targetKey=row['target_key'], ordinal=row['ordinal'], attempt=attempt, leaseToken=token)
    except BaseException:
        conn.execute('ROLLBACK')
        raise


def commit_item(conn, run_id, target_key, token, status, now, output_json=None):
    """Record a worker's result. Refused unless the caller holds the live lease for the target."""
    if status not in FINAL:
        raise QueueError('Invalid result status')
    conn.execute('BEGIN IMMEDIATE')
    try:
        row = conn.execute('SELECT status, lease_token, lease_until FROM exploration_item WHERE run_id=? AND target_key=?',
                           (run_id, target_key)).fetchone()
        if row is None or row['status'] != 'running' or row['lease_token'] != token or row['lease_until'] < now:
            raise QueueError('Lease is not held')  # lost, replaced or expired: late commits change nothing
        conn.execute('UPDATE exploration_item SET status=?, lease_token=NULL, lease_until=NULL, output_json=?, '
                     'evaluation_status=? WHERE run_id=? AND target_key=?',
                     (status, output_json, 'failed' if status == 'failed' else 'unknown' if status == 'blocked' else 'not_evaluated',
                      run_id, target_key))
        conn.execute('UPDATE exploration_attempt SET ended_at=?, result=? WHERE run_id=? AND lease_token=?',
                     (now, status, run_id, token))
        conn.execute('COMMIT')
    except BaseException:
        conn.execute('ROLLBACK')
        raise


def progress(conn, run_id):
    run = conn.execute('SELECT total, next_ordinal, exhausted FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
    if run is None:
        raise QueueError('Unknown run')
    counts = {r['status']: r['n'] for r in conn.execute(
        'SELECT status, COUNT(*) n FROM exploration_item WHERE run_id=? GROUP BY status', (run_id,))}
    total = run['total']
    return dict(total=total, enumerated=run['next_ordinal'], exhausted=bool(run['exhausted']), items=counts,
                remaining=None if total is None else str(int(total) - int(run['next_ordinal'])))
