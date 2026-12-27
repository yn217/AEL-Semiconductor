"""Opt-in durable enumeration of a canonical decision table's finite case space.

Uses the candidate queue in a separate local database. Registration never
evaluates a case or grants a review. No project records are modified.
"""
from datetime import datetime, timezone
import json

from sael.combination.canonical_combination_read import table as load_table
from sael.core import exploration_queue as queue
from sael.source.model_loader import digest


def _now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _plan(model, table_id):
    if not isinstance(table_id, str) or not table_id:
        raise ValueError('A table ID is required')
    if any(d.get('blocking') and d.get('entityId') == table_id for d in model.diagnostics):
        raise ValueError('Decision table has blocking diagnostics')
    result = load_table(model, table_id)
    if result is None:
        raise ValueError('Current canonical decision table unavailable')
    table, preview, review_digest = result
    if len(preview.outputs) > 2000:
        raise ValueError('Table exceeds the 2000-cell row limit')
    scope = dict(tableId=table_id, snapshotId=model.snapshot_id, profileId=model.profile,
                 axes=[(axis, values) for axis, values in preview.ordered],
                 total=str(preview.total), reviewDigest=review_digest, version=1)
    return preview, scope, digest(scope)


def _check_snapshot(conn, model, run_id, table_id, *, mutate):
    if not isinstance(run_id, str) or not 1 <= len(run_id) <= 128:
        raise ValueError('Invalid run ID')
    row = conn.execute('SELECT * FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
    if row is None:
        return
    if row['project_id'] != model.config['projectId'] or row['plan_id'] != table_id:
        raise queue.QueueError('Run belongs to another project or table')
    if (row['snapshot_id'], row['profile_id']) != (model.snapshot_id, model.profile):
        if mutate:
            queue.mark_stale(conn, run_id, digest([model.snapshot_id, model.profile]), _now())
        raise queue.QueueError('Run snapshot or profile changed; use a new run ID')


def _run(conn, model, run_id, table_id, plan_digest, *, mutate):
    if not isinstance(run_id, str) or not 1 <= len(run_id) <= 128:
        raise ValueError('Invalid run ID')
    row = conn.execute('SELECT * FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
    if row is None:
        return None
    if row['project_id'] != model.config['projectId'] or row['plan_id'] != table_id:
        raise queue.QueueError('Run belongs to another project or table')
    if (row['snapshot_id'], row['profile_id'], row['input_digest']) != (
            model.snapshot_id, model.profile, plan_digest):
        if mutate:
            queue.mark_stale(conn, run_id, plan_digest, _now())
        raise queue.QueueError('Run inputs changed; use a new run ID')
    if row['state'] in ('stale', 'canceled'):
        raise queue.QueueError('Run is no longer active')
    return row


def register_page(model, conn, run_id, table_id, size=100):
    if type(size) is not int or not 1 <= size <= 100:
        raise ValueError('Page size must be 1..100')
    _check_snapshot(conn, model, run_id, table_id, mutate=True)
    preview, scope, fingerprint = _plan(model, table_id)
    existing = _run(conn, model, run_id, table_id, fingerprint, mutate=True)
    if existing is None:
        conn.execute('BEGIN IMMEDIATE')
        try:
            queue.create_run(conn, dict(runId=run_id, projectId=model.config['projectId'],
                snapshotId=model.snapshot_id, profileId=model.profile, planId=table_id,
                planRevision=1, inputDigest=fingerprint, total=scope['total']), _now())
            conn.execute('UPDATE exploration_run SET frozen_input_json=? WHERE run_id=?',
                         (json.dumps(scope, sort_keys=True), run_id))
            conn.execute('COMMIT')
        except BaseException:
            conn.execute('ROLLBACK')
            raise
    progress = queue.progress(conn, run_id)
    start = int(progress['enumerated'])
    if not progress['exhausted']:
        page = preview.page(start, min(size, max(1, 2000 // len(preview.outputs))))
        rows = page['rows']
        end = start + len(rows)
        items = [(str(start + i), row['id']) for i, row in enumerate(rows)]
        queue.save_page(conn, run_id, str(start), items, str(end), end == preview.total, _now())
        progress = queue.progress(conn, run_id)
    return dict(runId=run_id, scope=scope, progress=progress, evaluated=False, approved=False)


def inspect_run(model, conn, run_id, table_id, start='0', size=100):
    import re
    if not isinstance(start, str) or not re.fullmatch(r'0|[1-9][0-9]{0,127}', start):
        raise ValueError('Invalid decimal start')
    if type(size) is not int or not 1 <= size <= 100:
        raise ValueError('Page size must be 1..100')
    _check_snapshot(conn, model, run_id, table_id, mutate=False)
    preview, scope, fingerprint = _plan(model, table_id)
    if _run(conn, model, run_id, table_id, fingerprint, mutate=False) is None:
        raise queue.QueueError('Unknown run')
    progress = queue.progress(conn, run_id)
    first, registered = int(start), int(progress['enumerated'])
    if first > registered:
        raise ValueError('Start exceeds registered range')
    end = min(first + size, registered)
    records = conn.execute('SELECT ordinal,target_key,status FROM exploration_item WHERE run_id=? '
                           'AND (length(ordinal)>? OR (length(ordinal)=? AND ordinal>=?)) '
                           'ORDER BY length(ordinal),ordinal LIMIT ?',
                           (run_id, len(start), len(start), start, end-first)).fetchall()
    return dict(runId=run_id, scope=scope, progress=progress,
                items=[dict(ordinal=r['ordinal'], caseId=r['target_key'], status=r['status']) for r in records],
                next=str(end) if end < registered else None, evaluated=False, approved=False)


def compare_run(model, conn, run_id, table_id, start='0', size=100):
    """Read a bounded old-run page against the current plan without reusing old decisions."""
    import re
    if not isinstance(run_id, str) or not 1 <= len(run_id) <= 128:
        raise ValueError('Invalid run ID')
    if not isinstance(start, str) or not re.fullmatch(r'0|[1-9][0-9]{0,127}', start):
        raise ValueError('Invalid decimal start')
    if type(size) is not int or not 1 <= size <= 100:
        raise ValueError('Page size must be 1..100')
    run = conn.execute('SELECT * FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
    if not run or run['project_id'] != model.config['projectId'] or run['plan_id'] != table_id:
        raise queue.QueueError('Unknown run for this project and table')
    progress = queue.progress(conn, run_id)
    first, registered = int(start), int(progress['enumerated'])
    if first > registered:
        raise ValueError('Start exceeds registered range')
    try:
        preview, scope, fingerprint = _plan(model, table_id)
    except ValueError:
        preview, scope, fingerprint = None, None, None
    changed = fingerprint != run['input_digest'] or (run['snapshot_id'], run['profile_id']) != (model.snapshot_id, model.profile)
    end = min(first + size, registered)
    rows = conn.execute('SELECT ordinal,target_key,status FROM exploration_item WHERE run_id=? '
                        'AND (length(ordinal)>? OR (length(ordinal)=? AND ordinal>=?)) '
                        'ORDER BY length(ordinal),ordinal LIMIT ?', (run_id, len(start), len(start), start, end-first))
    items = []
    for row in rows:
        ordinal = int(row['ordinal'])
        current = None
        if preview is not None and ordinal < preview.total:
            current = preview.page(ordinal, 1)['rows'][0]['id']
        items.append(dict(ordinal=row['ordinal'], oldCaseId=row['target_key'], oldStatus=row['status'],
                          status='stale' if changed or run['state'] == 'stale' else row['status'],
                          currentAtOrdinal=current, sameIdentity=None if preview is None else current == row['target_key']))
    return dict(runId=run_id, previousScope=json.loads(run['frozen_input_json']), currentScope=scope,
                inputsChanged=changed, currentAvailable=preview is not None, progress=progress, items=items,
                next=str(end) if end < registered else None, evaluated=False, approved=False)
