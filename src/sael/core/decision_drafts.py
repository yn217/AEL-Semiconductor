"""Versioned local decision-table candidates. Source previews are never edited."""

from sael.project.resources import RESOURCE_ROOT
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from jsonschema import Draft202012Validator
from decision_table import DecisionTablePreview
from model_loader import safe_path, unique
from preview_file import read_preview


class DecisionDraftConflict(ValueError):
    pass


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _path(root):
    for suffix in ('', '-journal', '-wal', '-shm'):
        safe_path(root, '.sael-workbench/decision-drafts.sqlite' + suffix)
    return safe_path(root, '.sael-workbench/decision-drafts.sqlite')


def base(model):
    raw, digest = read_preview(safe_path(model.root, 'analysis/decision-table-preview.json'))
    table = json.loads(raw, object_pairs_hook=unique)
    if table['profileId'] != model.profile:
        raise DecisionDraftConflict('Profile changed')
    return table, digest


@lru_cache(maxsize=1)
def _rule_validator():
    schema = json.loads((RESOURCE_ROOT / 'contracts/schemas/combination-record-candidate.schema.json').read_text(encoding='utf8'))
    # The existing preview uses signal names and numeric partition labels.
    # Preserve those local IDs while retaining the candidate expectation and
    # source-anchor contracts. This is a preview dialect, not a canonical record.
    definitions = schema['$defs']
    local_id = {'type': 'string', 'pattern': r'^[A-Za-z0-9_.-]+$'}
    rule = definitions['rule']['properties']
    rule['selector']['propertyNames'] = local_id
    rule['selector']['additionalProperties']['items'] = local_id
    rule['expectations']['propertyNames'] = local_id
    return Draft202012Validator({'$ref': '#/$defs/rule', '$defs': definitions})


def validate(model, table, original):
    if (not isinstance(table, dict) or set(table) != {'id', 'profileId', 'title', 'axes', 'outputs', 'rules'}
            or table['id'] != original['id'] or table['profileId'] != model.profile
            or not isinstance(table['title'], str) or not 1 <= len(table['title']) <= 200):
        raise ValueError('Invalid candidate table')
    if len(_json(table).encode()) > 1024 * 1024:
        raise ValueError('Candidate exceeds size limit')
    for field in ('axes', 'outputs', 'rules'):
        if not isinstance(table[field], list) or len(table[field]) > 10000:
            raise ValueError('Invalid candidate collection')
    import re
    def valid_id(value):
        return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.-]+', value) is not None
    for axis in table['axes']:
        if (not isinstance(axis, dict) or set(axis) != {'id', 'partitions'} or not valid_id(axis['id'])
                or not isinstance(axis['partitions'], list) or not axis['partitions']):
            raise ValueError('Invalid axis')
        ids = []
        for partition in axis['partitions']:
            if not isinstance(partition, dict) or set(partition) != {'id'} or not valid_id(partition['id']):
                raise ValueError('Invalid partition')
            ids.append(partition['id'])
        if len(set(ids)) != len(ids):
            raise ValueError('Duplicate partition')
    if any(not isinstance(o, dict) or set(o) != {'id'} or not valid_id(o['id']) for o in table['outputs']):
        raise ValueError('Invalid output')
    for rule in table['rules']:
        if not _rule_validator().is_valid(rule):
            raise ValueError('Invalid rule')
        anchors = list(rule['sourceAnchorRefs']) + list(rule['priorityAnchorRefs'])
        for value in rule['expectations'].values():
            anchors.extend(value['sourceAnchorRefs'])
        if any(a not in model.resolved or model.records.get(a, {}).get('kind') != 'Anchor' for a in anchors):
            raise ValueError('Unresolved source anchor')
    DecisionTablePreview(table)  # Checks duplicate IDs, selectors and output references.


def load(model):
    original, digest = base(model)
    path = _path(model.root)
    row = None
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_revision'").fetchone():
                row = db.execute('SELECT revision,payload FROM decision_revision WHERE table_id=? AND profile=? '
                                 'ORDER BY revision DESC LIMIT 1', (original['id'], model.profile)).fetchone()
    if not row:
        return dict(revision=0, baseDigest=digest, snapshotId=model.snapshot_id, status='draft', table=original)
    payload = json.loads(row[1])
    return dict(payload, revision=row[0], stale=payload['baseDigest'] != digest
                or payload['snapshotId'] != model.snapshot_id,
                currentBaseDigest=digest, currentSnapshotId=model.snapshot_id)


def _digest(table):
    return sha256(_json(table).encode()).hexdigest()


def _approval_impact(before, after, approved):
    import decision_diff
    old_rules = {rule['id']: rule for rule in before['rules']}
    new_rules = {rule['id']: rule for rule in after['rules']}
    affected = [key for key in approved if old_rules.get(key) != new_rules.get(key)]
    old_axes = {a['id']: a for a in before['axes']}
    new_axes = {a['id']: a for a in after['axes']}
    moved = {}
    for axis in old_axes.keys() | new_axes.keys():
        old, new = old_axes.get(axis, {}), new_axes.get(axis, {})
        old_parts = {p['id']: p for p in old.get('partitions', [])}
        new_parts = {p['id']: p for p in new.get('partitions', [])}
        changed_parts = {p for p in old_parts.keys() | new_parts.keys() if old_parts.get(p) != new_parts.get(p)}
        metadata_changed = ({k:v for k,v in old.items() if k != 'partitions'} !=
                            {k:v for k,v in new.items() if k != 'partitions'})
        if changed_parts or metadata_changed:
            moved[axis] = None if metadata_changed else changed_parts
    # A partition can change meaning while retaining its ID.
    widened = [key for key in approved if key in new_rules and new_rules[key] == old_rules.get(key)
               and any(parts is None or a not in new_rules[key]['selector'] or
                       bool(parts.intersection(new_rules[key]['selector'][a])) for a, parts in moved.items())]
    overlap = decision_diff.overlapping_approval_impact(before, after, approved)
    old_outputs = {o['id']: o for o in before['outputs']}
    new_outputs = {o['id']: o for o in after['outputs']}
    changed_outputs = {key for key in old_outputs.keys() | new_outputs.keys()
                       if old_outputs.get(key) != new_outputs.get(key)}
    output_affected = [key for key in approved if key in old_rules
                       and changed_outputs.intersection(old_rules[key]['expectations'])]
    return dict(changedRulesCount=len(affected), changedRules=affected[:100],
                coverageChangedRulesCount=len(widened), coverageChangedRules=widened[:100],
                overlappingRulesCount=len(overlap['ruleIds']),
                overlappingRules=overlap['ruleIds'][:100], overlapAnalysisComplete=overlap['complete'],
                outputChangedRulesCount=len(output_affected), outputChangedRules=output_affected[:100],
                domainOrOutputsChanged=bool(moved) or old_outputs != new_outputs)


def diff(model, revision):
    import decision_diff
    import decision_rule_review
    original, digest = base(model)
    candidate = load(model)
    if not revision or candidate['revision'] != revision or candidate.get('stale'):
        raise DecisionDraftConflict('Decision draft changed')
    result = decision_diff.compare(original, candidate['table'])
    reviews = decision_rule_review.current(model, (model.profile, model.snapshot_id, original['id'], digest))
    approved = sorted(key for key, value in reviews.items() if value['decision'] == 'approved')
    result.update(revision=revision, baseDigest=digest,
                  baseApprovals=dict(count=len(approved), ids=approved[:100]),
                  approvalImpact=_approval_impact(original, candidate['table'], approved),
                  approvalNote='保存候補は別の版として再レビューが必要です。')
    if revision > 1:
        path = _path(model.root)
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            row = db.execute('SELECT payload FROM decision_revision WHERE table_id=? AND profile=? AND revision=?',
                             (original['id'], model.profile, revision - 1)).fetchone()
        if not row:
            raise DecisionDraftConflict('Previous decision draft is unavailable')
        previous = json.loads(row[0])
        previous_reviews = decision_rule_review.current(
            model, (model.profile, previous['snapshotId'], original['id'], _digest(previous['table'])))
        previous_approved = sorted(key for key, value in previous_reviews.items() if value['decision'] == 'approved')
        result['previousVersion'] = dict(fromRevision=revision - 1, toRevision=revision,
                                         **decision_diff.compare(previous['table'], candidate['table']),
                                         approvals=dict(count=len(previous_approved), ids=previous_approved[:100]),
                                         approvalImpact=_approval_impact(previous['table'], candidate['table'],
                                                                         previous_approved))
    return result


def save(model, *, expected_snapshot, expected_digest, expected_revision, table, reason, rebase=False):
    original, digest = base(model)
    if expected_snapshot != model.snapshot_id or expected_digest != digest:
        raise DecisionDraftConflict('Snapshot or source preview changed')
    if (type(expected_revision) is not int or expected_revision < 0 or type(rebase) is not bool
            or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 2000):
        raise ValueError('Invalid revision or reason')
    validate(model, table, original)
    path = _path(model.root)
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS decision_revision (table_id TEXT, profile TEXT, revision INTEGER, '
                   'payload TEXT NOT NULL, PRIMARY KEY(table_id,profile,revision))')
        current = db.execute('SELECT COALESCE(MAX(revision),0) FROM decision_revision WHERE table_id=? AND profile=?',
                             (original['id'], model.profile)).fetchone()[0]
        if current != expected_revision:
            # A response may have been lost after COMMIT. Replay only the
            # immediately following revision with exactly the same inputs.
            # A later edit still requires the caller to reload.
            if current == expected_revision + 1:
                row = db.execute('SELECT payload FROM decision_revision WHERE table_id=? AND profile=? AND revision=?',
                                 (original['id'], model.profile, current)).fetchone()
                committed = json.loads(row[0]) if row else None
                if (committed and committed['snapshotId'] == model.snapshot_id
                        and committed['baseDigest'] == digest and _json(committed['table']) == _json(table)
                        and committed['reason'] == reason.strip()
                        and committed['rebasedFromRevision'] == (expected_revision if rebase else None)):
                    return committed
            raise DecisionDraftConflict('Draft revision changed')
        previous = db.execute('SELECT payload FROM decision_revision WHERE table_id=? AND profile=? AND revision=?',
                              (original['id'], model.profile, current)).fetchone()
        old = json.loads(previous[0]) if previous else None
        changed_base = bool(old and (old['baseDigest'], old['snapshotId']) != (digest, model.snapshot_id))
        if changed_base != rebase:
            raise DecisionDraftConflict('Explicit rebase required for changed base')
        payload = dict(revision=current + 1, baseDigest=digest, snapshotId=model.snapshot_id, status='draft',
                       table=table, reason=reason.strip(), rebasedFromRevision=current if rebase else None,
                       createdAt=datetime.now(timezone.utc).isoformat())
        db.execute('INSERT INTO decision_revision VALUES (?,?,?,?)',
                   (original['id'], model.profile, current + 1, _json(payload)))
    return payload
