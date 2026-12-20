"""Connect manual gap review to the local journal without changing source files."""
from dataclasses import asdict, replace
from contextlib import closing
from hashlib import sha256
import json
import re
import sqlite3

from gap_journal import GapJournal
from gap_review import GapConflict, GapState, current_view
from interaction_preview import gap_candidates
from model_loader import safe_path


def _journal(root):
    for suffix in ('', '-journal', '-wal', '-shm'):
        safe_path(root, '.sael-workbench/gap-actions.sqlite' + suffix)
    return GapJournal(safe_path(root, '.sael-workbench/gap-actions.sqlite'))


def _digest(gap):
    return sha256(json.dumps(gap, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':')).encode()).hexdigest()


def _candidate(model, gap_id):
    if not re.fullmatch(r'GAP-[A-F0-9]{16}', gap_id):
        raise ValueError('Invalid gap ID')
    gap = next((g for g in gap_candidates(model) if g['id'] == gap_id), None)
    if gap is None:
        raise KeyError(gap_id)
    digest = _digest(gap)
    missing = (gap['code'],) if gap['code'] in ('missing_basis', 'unresolved_basis', 'no_expectation') else ()
    state = GapState(gap_id, 1, digest, model.profile, tuple(gap['caseRefs']),
                     tuple(gap['expectationRefs'] or gap['caseRefs']), missing)
    return gap, state


def review_counts(model, gaps):
    journal = _journal(model.root)
    counts = dict(confirmed=0, resolved=0, acceptedRisk=0)
    if not journal.path.exists():
        return counts
    with closing(sqlite3.connect(journal.path.as_uri() + '?mode=ro', uri=True)) as db:
        rows = dict(db.execute('SELECT gap_id,state FROM gap_state'))
    for gap in gaps:
        if gap['id'] not in rows:
            continue
        state = json.loads(rows[gap['id']])
        if state['digest'] != _digest(gap) or state['profile'] != model.profile:
            continue
        counts['confirmed'] += state['review'] == 'confirmed'
        counts['resolved'] += state['review'] == 'confirmed' and state['disposition'] == 'resolved'
        counts['acceptedRisk'] += state['review'] == 'confirmed' and state['disposition'] == 'accepted_risk'
    return counts


def available_actions(state):
    pair = state.review, state.disposition
    if state.review == 'stale':
        return ['reassess']
    if pair == ('candidate', 'open'):
        return ['confirm', 'reject', 'request_input']
    if pair == ('candidate', 'needs_input'):
        return ['confirm', 'reject']
    if pair == ('rejected', 'open') or pair in (('confirmed', 'resolved'), ('confirmed', 'accepted_risk')):
        return ['reopen']
    if state.review == 'confirmed' and state.disposition in ('open', 'needs_input', 'draft_ready', 'awaiting_change', 'recheck'):
        actions = ['accept_risk']
        if state.disposition == 'open':
            actions.append('request_input')
        if state.disposition in ('open', 'draft_ready'):
            actions.append('awaiting_change')
        return actions
    return []


def view(model, gap_id):
    gap, candidate = _candidate(model, gap_id)
    journal = _journal(model.root)
    try:
        stored = journal.read(gap_id) if journal.path.exists() else candidate
    except KeyError:
        stored = candidate
    state = current_view(stored, stored.revision, candidate.digest, model.profile)
    anchors = {}
    for key in gap['sourceAnchorRefs']:
        record = model.records.get(key)
        if record and key in model.resolved and key in model.anchor_spans:
            anchors[key] = dict(artifact=record['artifact'], span=model.anchor_spans[key])
    return dict(gap=gap, state=asdict(state), currentDigest=candidate.digest, actions=available_actions(state),
                snapshotId=model.snapshot_id, profileId=model.profile, anchors=anchors)


def submit(model, body):
    required = {'id', 'gapId', 'expectedRevision', 'expectedDigest', 'previousActionId',
                'snapshotId', 'profileId', 'action', 'reason', 'relatedRefs',
                'actorId', 'limitedScopeAcknowledged', 'confirmedByUser'}
    if (set(body) not in (required, required | {'expectedCurrentDigest'})
            or body['confirmedByUser'] is not True):
        raise ValueError('Explicit review confirmation required')
    if (not isinstance(body['id'], str) or not re.fullmatch(r'GA-[A-F0-9]{32}', body['id'])
            or not isinstance(body['actorId'], str) or not 1 <= len(body['actorId'].strip()) <= 100
            or not isinstance(body['reason'], str) or not 1 <= len(body['reason'].strip()) <= 2000
            or type(body['expectedRevision']) is not int
            or type(body['limitedScopeAcknowledged']) is not bool
            or not isinstance(body['relatedRefs'], list)
            or not all(isinstance(x, str) for x in body['relatedRefs'])
            or body['action'] not in ('confirm', 'reject', 'request_input', 'reassess',
                                      'accept_risk', 'reopen', 'awaiting_change')):
        raise ValueError('Invalid review fields')
    if (body['snapshotId'], body['profileId']) != (model.snapshot_id, model.profile):
        raise GapConflict('Snapshot or profile changed')
    gap, candidate = _candidate(model, body['gapId'])
    journal = _journal(model.root)
    if body['action'] == 'reassess':
        if not journal.path.exists() or body.get('expectedCurrentDigest') != candidate.digest:
            raise GapConflict('Current candidate changed')
        newer = replace(candidate, revision=body['expectedRevision'] + 1)
        state = journal.advance_version(newer, expected_revision=body['expectedRevision'],
            expected_digest=body['expectedDigest'], expected_head=body['previousActionId'], review_event=body)
        return dict(state=asdict(state), applied=True)
    if 'expectedCurrentDigest' in body:
        raise ValueError('Unexpected current digest')
    journal.path.parent.mkdir(exist_ok=True)
    state = journal.initialize(candidate)
    if (state.revision, state.digest) != (body['expectedRevision'], body['expectedDigest']):
        raise GapConflict('Gap revision changed')
    refs = {key: model.records[key]['kind'] for key in gap['sourceAnchorRefs']
            if key in model.resolved and key in model.records}
    refs.update({key: 'Case' for key in gap['caseRefs']})
    action = dict(id=body['id'], gapRef=body['gapId'], gapRevision=body['expectedRevision'],
        gapDigest=body['expectedDigest'], profileId=body['profileId'],
        previousActionId=body['previousActionId'], action=body['action'], reason=body['reason'],
        relatedRefs=body['relatedRefs'], actorId=body['actorId'],
        limitedScopeAcknowledged=body['limitedScopeAcknowledged'],
        recheckSnapshotId=None, evaluationDigest=None)
    def verify(_, *, limited_scope_required):
        return not limited_scope_required or body['limitedScopeAcknowledged']
    result, applied = journal.submit(action, verify_review=verify, references=refs,
                                     snapshot_id=model.snapshot_id, rechecks={})
    return dict(state=asdict(result), applied=applied)
