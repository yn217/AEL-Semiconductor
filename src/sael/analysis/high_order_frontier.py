"""Resumable M3 skeleton registration. Registration never implies evaluation."""
from contextlib import closing
import json
import re
import sqlite3

from sael.source.model_loader import safe_path
from sael.core.plan_assessments import Conflict
from . import high_order_exploration as high


def _path(model):
    for suffix in ('', '-journal', '-wal', '-shm'):
        safe_path(model.root, '.sael-workbench/high-order.sqlite' + suffix)
    return safe_path(model.root, '.sael-workbench/high-order.sqlite')


def _scope(model, record, catalog_digest=None):
    inputs = record['inputs']
    if inputs['snapshotId'] != model.snapshot_id:
        raise Conflict('Snapshot changed')
    if catalog_digest is not None and (not isinstance(catalog_digest, str) or not re.fullmatch(r'[a-f0-9]{64}', catalog_digest)):
        raise ValueError('Invalid catalog digest')
    return high.digest([model.profile, record['inputDigest'], catalog_digest])


def page(model, record, *, start=0, limit=50, catalog_digest=None):
    """Read registered skeletons from the current snapshot and profile."""
    scope = _scope(model, record, catalog_digest)
    if type(start) is not int or start < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Invalid page')
    path = _path(model)
    if not path.exists():
        raise Conflict('Exploration not registered')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        row = db.execute('SELECT cursor FROM plan WHERE scope=?', (scope,)).fetchone()
        if not row:
            raise Conflict('Exploration not registered')
        cursor = int(row[0])
        if start > cursor:
            raise ValueError('Page exceeds registered skeletons')
        end = min(cursor, start + limit)
        rows = []
        for ordinal in range(start, end):
            item = db.execute('SELECT payload FROM skeleton WHERE scope=? AND ordinal=?',
                              (scope, str(ordinal))).fetchone()
            if not item:
                raise Conflict('Registered skeleton missing')
            rows.append(dict(ordinal=str(ordinal), **json.loads(item[0])))
    return dict(scopeDigest=scope, registered=str(cursor), rows=rows,
                next=str(end) if end < cursor else None)


def advance(model, record, *, expected_next, budget, limit=50, catalog_digest=None):
    """Atomically register a page of skeletons and advance its cursor.

    The record is rebuilt to reject altered counts or stale snapshot inputs.
    Budget is cumulative. Unknown or unevaluated cases remain queued.
    """
    inputs = record['inputs']
    if inputs['snapshotId'] != model.snapshot_id:
        raise Conflict('Snapshot changed')
    if type(inputs['arity']) is not int or not 1 <= inputs['arity'] <= 256:
        raise ValueError('Arity must be within 1..256')
    fresh = high.build_record(model.snapshot_id, inputs['operations'], inputs['kind'], inputs['arity'],
                              inputs['maxArity'], inputs.get('resources'), inputs['domains'],
                              inputs['approvedSchedule'], inputs.get('maxEdges'), inputs.get('maxInFlight'))
    if record != fresh:
        raise Conflict('Exploration record changed')
    if (type(expected_next) is not int or expected_next < 0 or type(budget) is not int or budget < 1
            or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError('Invalid cursor, budget or page size')
    scope = _scope(model, fresh, catalog_digest)
    total = int(fresh['skeletonTotal'])
    path = _path(model)
    path.parent.mkdir(exist_ok=True)
    _path(model)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS plan (scope TEXT PRIMARY KEY, cursor TEXT NOT NULL, budget TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS skeleton (scope TEXT, ordinal TEXT, payload TEXT NOT NULL, '
                   'PRIMARY KEY(scope, ordinal))')
        row = db.execute('SELECT cursor,budget FROM plan WHERE scope=?', (scope,)).fetchone()
        cursor, prior_budget = (int(row[0]), int(row[1])) if row else (0, 0)
        if expected_next != cursor:
            raise Conflict('Exploration cursor changed')
        if budget < prior_budget or budget < cursor:
            raise ValueError('Budget cannot decrease')
        end = min(total, budget, cursor + limit)
        for ordinal in range(cursor, end):
            item = high.skeleton_at(inputs['kind'], inputs['operations'], inputs['arity'], ordinal, inputs['maxArity'])
            db.execute('INSERT INTO skeleton VALUES (?,?,?)',
                       (scope, str(ordinal), json.dumps(dict(operations=item, state='queued'))))
        db.execute('INSERT INTO plan VALUES (?,?,?) ON CONFLICT(scope) DO UPDATE SET '
                   'cursor=excluded.cursor,budget=excluded.budget', (scope, str(end), str(budget)))
    return dict(scopeDigest=scope, total=str(total), next=str(end), budget=str(budget),
                state='enumerated' if end == total else 'budget_stopped' if end >= budget else 'partial',
                evaluationComplete=False, reviewComplete=False)
