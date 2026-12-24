"""Local, explicitly reviewed decision-case classifications."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

from decision_rule_review import context
from decision_table import case_id
from model_loader import safe_path


class CaseReviewConflict(ValueError):
    pass


def path(root):
    for suffix in ('', '-journal', '-wal', '-shm'):
        safe_path(root, '.sael-workbench/decision-case-reviews.sqlite' + suffix)
    return safe_path(root, '.sael-workbench/decision-case-reviews.sqlite')


def read(model, digest, table_id, ids):
    if not ids:
        return {}
    file = path(model.root)
    if not file.exists():
        return {}
    with closing(sqlite3.connect(file.as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review'").fetchone():
            return {}
        marks = ','.join('?' for _ in ids)
        rows = db.execute(f"""SELECT case_id, revision, payload FROM (
            SELECT case_id, revision, payload, ROW_NUMBER() OVER
            (PARTITION BY case_id ORDER BY revision DESC) AS n FROM review
            WHERE profile=? AND snapshot=? AND table_id=? AND digest=? AND case_id IN ({marks})
            ) WHERE n=1""", (model.profile, model.snapshot_id, table_id, digest, *ids))
        return {key: dict(json.loads(payload), revision=revision) for key, revision, payload in rows}


def generation(model):
    file = path(model.root)
    if not file.exists():
        return 0
    with closing(sqlite3.connect(file.as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review'").fetchone():
            return 0
        return db.execute('SELECT COALESCE(MAX(rowid),0) FROM review').fetchone()[0]


def submit(model, body):
    fields = {'snapshotId', 'previewDigest', 'draftRevision', 'selections', 'revision',
              'applicability', 'reachability', 'stimulusLegality', 'anchorRefs', 'reviewer', 'reason'}
    if not isinstance(body, dict) or set(body) != fields:
        raise ValueError('Invalid case review fields')
    if (type(body['draftRevision']) is not int or body['draftRevision'] < 0
            or type(body['revision']) is not int or body['revision'] < 0):
        raise ValueError('Invalid revision')
    table, digest = context(model, body['draftRevision'])
    if body['snapshotId'] != model.snapshot_id or body['previewDigest'] != digest:
        raise CaseReviewConflict('Decision preview changed')
    axes = {a['id']: {p['id'] for p in a['partitions']} for a in table['axes']}
    selections = body['selections']
    if (not isinstance(selections, dict) or set(selections) != set(axes)
            or any(not isinstance(v, str) or v not in axes[k] for k, v in selections.items())):
        raise ValueError('Invalid case selections')
    for field, allowed in (
        ('applicability', ('applicable', 'excluded', 'unknown')),
        ('reachability', ('reachable', 'unreachable', 'unknown')),
        ('stimulusLegality', ('allowed', 'forbidden', 'unknown')),
    ):
        if body[field] not in allowed:
            raise ValueError('Invalid classification')
    refs = body['anchorRefs']
    if (not isinstance(refs, list) or len(refs) > 32
            or any(not isinstance(a, str) or a not in model.resolved
                   or model.records.get(a, {}).get('kind') != 'Anchor' for a in refs)
            or len(set(refs)) != len(refs)):
        raise ValueError('Invalid source anchors')
    classified = any(body[k] != 'unknown' for k in ('applicability', 'reachability', 'stimulusLegality'))
    if classified and not refs:
        raise ValueError('Resolved source anchors required')
    if any(not isinstance(body[k], str) or not 1 <= len(body[k].strip()) <= limit
           for k, limit in (('reviewer', 100), ('reason', 2000))):
        raise ValueError('Reviewer and reason required')
    key = case_id(table['id'], model.profile, selections)
    scope = (model.profile, model.snapshot_id, table['id'], digest, key)
    file = path(model.root)
    file.parent.mkdir(exist_ok=True)
    path(model.root)
    with closing(sqlite3.connect(file, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("""CREATE TABLE IF NOT EXISTS review (
            profile TEXT, snapshot TEXT, table_id TEXT, digest TEXT, case_id TEXT,
            revision INTEGER, payload TEXT NOT NULL,
            PRIMARY KEY(profile,snapshot,table_id,digest,case_id,revision))""")
        revision = db.execute("""SELECT COALESCE(MAX(revision),0) FROM review
            WHERE profile=? AND snapshot=? AND table_id=? AND digest=? AND case_id=?""", scope).fetchone()[0]
        if revision != body['revision']:
            raise CaseReviewConflict('Case review revision changed')
        payload = {k: body[k] for k in ('applicability', 'reachability', 'stimulusLegality', 'anchorRefs')}
        payload.update(reviewer=body['reviewer'].strip(), reason=body['reason'].strip(),
                       createdAt=datetime.now(timezone.utc).isoformat())
        db.execute('INSERT INTO review VALUES (?,?,?,?,?,?,?)',
                   (*scope, revision + 1, json.dumps(payload, ensure_ascii=False)))
    return dict(payload, revision=revision + 1)
