"""Local, unapproved revisions of manual interaction candidates."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sqlite3

from interaction_preview import _compile, load_interaction
from model_loader import safe_path


class InteractionDraftConflict(ValueError):
    pass


def _path(root):
    for suffix in ('', '-journal', '-wal', '-shm'):
        safe_path(root, '.sael-workbench/interaction-drafts.sqlite' + suffix)
    return safe_path(root, '.sael-workbench/interaction-drafts.sqlite')


def _encode(table):
    return json.dumps(table, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def load(model):
    table, _, _, digest = load_interaction(model)
    path = _path(model.root)
    row = None
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='revision'").fetchone():
                row = db.execute('SELECT revision,payload FROM revision WHERE profile=? ORDER BY revision DESC LIMIT 1',
                                 (model.profile,)).fetchone()
    if not row:
        return dict(revision=0, baseDigest=digest, snapshotId=model.snapshot_id, status='draft', table=table)
    payload = json.loads(row[1])
    return dict(payload, stale=(payload['baseDigest'], payload['snapshotId']) != (digest, model.snapshot_id),
                currentBaseDigest=digest)


def validate(model, table, original):
    if (not isinstance(table, dict) or set(table) != {'title', 'profileId', 'operations', 'cases'}
            or table['profileId'] != model.profile or not isinstance(table['title'], str)
            or not 1 <= len(table['title']) <= 200 or not isinstance(table['operations'], dict)
            or not isinstance(table['cases'], list) or len(table['cases']) > 10000):
        raise ValueError('Invalid interaction candidate')
    raw = _encode(table).encode()
    if len(raw) > 1024 * 1024:
        raise ValueError('Candidate exceeds size limit')
    try:
        for case in table['cases']:
            if (not isinstance(case, dict) or not isinstance(case.get('id'), str)
                    or not re.fullmatch(r'[A-Z][A-Z0-9_-]{0,127}', case['id'])
                    or not isinstance(case.get('title'), str) or not isinstance(case.get('initial'), str)
                    or any(not isinstance(case.get(field), list) for field in
                           ('steps', 'occurrences', 'relations', 'resourceRelations', 'expectations'))):
                raise ValueError('Invalid interaction case')
            for step in case['steps']:
                if (not isinstance(step.get('stimuli'), dict)
                        or any(not isinstance(k, str) or not isinstance(v, str) for k, v in step['stimuli'].items())):
                    raise ValueError('Invalid step stimulus')
            bindings = case.get('resourceBindings', [])
            if not isinstance(bindings, list):
                raise ValueError('Invalid resource bindings')
            labels = set()
            for binding in bindings:
                label, resource, coordinates = binding['label'], binding['resourceRef'], binding['coordinates']
                if (not isinstance(label, str) or not re.fullmatch(r'[A-Z][A-Z0-9_-]*', label)
                        or label in labels or not isinstance(resource, str) or not resource
                        or not isinstance(coordinates, dict)):
                    raise ValueError('Invalid resource binding')
                labels.add(label)
            if any(o.get('resourceLabel') is not None and o['resourceLabel'] not in labels
                   for o in case['occurrences']):
                raise ValueError('Unknown resource label')
            for expectation in case['expectations']:
                if (not isinstance(expectation.get('observable'), str)
                        or not isinstance(expectation.get('value'), (str, type(None)))):
                    raise ValueError('Invalid expectation')
        _compile(raw)
        for case in table['cases']:
            for expectation in case['expectations']:
                refs = expectation['sourceAnchorRefs']
                if any(not isinstance(ref, str) or ref not in model.resolved
                       or model.records.get(ref, {}).get('kind') != 'Anchor' for ref in refs):
                    raise ValueError('Unresolved source anchor')
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError('Invalid interaction references') from exc


def save(model, *, snapshot, digest, revision, table, reason, rebase=False):
    original, _, _, current_digest = load_interaction(model)
    if snapshot != model.snapshot_id or digest != current_digest:
        raise InteractionDraftConflict('Snapshot or source preview changed')
    if (type(revision) is not int or revision < 0 or type(rebase) is not bool or not isinstance(reason, str)
            or not 1 <= len(reason.strip()) <= 2000):
        raise ValueError('Invalid revision or reason')
    validate(model, table, original)
    path = _path(model.root)
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS revision (profile TEXT, revision INTEGER, payload TEXT NOT NULL, '
                   'PRIMARY KEY(profile,revision))')
        row = db.execute('SELECT revision,payload FROM revision WHERE profile=? ORDER BY revision DESC LIMIT 1',
                         (model.profile,)).fetchone()
        current = row[0] if row else 0
        old = json.loads(row[1]) if row else None
        if current != revision:
            # Recover only the immediately committed identical request.
            if (current == revision + 1 and old and old['snapshotId'] == snapshot
                    and old['baseDigest'] == digest and _encode(old['table']) == _encode(table)
                    and old['reason'] == reason.strip()
                    and old['rebasedFromRevision'] == (revision if rebase else None)):
                return old
            raise InteractionDraftConflict('Draft revision changed')
        changed = bool(old and (old['baseDigest'], old['snapshotId']) != (digest, snapshot))
        if changed != rebase:
            raise InteractionDraftConflict('Explicit rebase required')
        result = dict(revision=revision+1, baseDigest=digest, snapshotId=snapshot, status='draft', table=table,
                      reason=reason.strip(), rebasedFromRevision=revision if rebase else None,
                      createdAt=datetime.now(timezone.utc).isoformat())
        db.execute('INSERT INTO revision VALUES (?,?,?)', (model.profile, revision+1, _encode(result)))
    return result
