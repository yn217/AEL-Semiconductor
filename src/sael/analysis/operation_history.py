"""Read-only import and display of EXT-154 operation history (candidate, not adopted by contract review).

Nothing here writes, signs or replays history. Local records are claims, not an authenticated audit trail;
the hash-chain check detects inconsistency only and cannot detect truncation or full regeneration.
"""
import hashlib
import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path

CATEGORIES = ('SPEC', 'RTL', 'TRACE', 'VERIFY', 'REVIEW', 'AI', 'EDA', 'WORKTREE', 'EXPORT', 'ADMIN')
ACTOR_KINDS = ('human', 'ai', 'service', 'plugin', 'external', 'unknown')
ASSURANCES = ('local_claim', 'authenticated', 'verified_service', 'unknown')
OUTCOMES = ('requested', 'validated', 'committed', 'rejected', 'failed', 'cancelled', 'recovery_required')
MAX_BYTES = 64 * 1024**2


def _category(action):
    if isinstance(action, str):
        head = action.replace(':', '.').split('.', 1)[0].strip().upper()
        if head in CATEGORIES:
            return head
    return 'UNKNOWN'


def _time(value):
    """Return (UTC ISO text, original offset text) or (None, None) when unparsable."""
    if not isinstance(value, str):
        return None, None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None, None
    if parsed.tzinfo is None:
        return None, None
    return parsed.astimezone(tz=__import__('datetime').timezone.utc).isoformat(), value[-6:] if value[-1] != 'Z' else 'Z'


def canonical_digest(record):
    body = {k: v for k, v in record.items() if k != 'eventHash'}
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return 'sha256:' + hashlib.sha256(raw.encode()).hexdigest()


def normalize(record):
    """Build a display view; the untouched record stays under `raw`. Unknown actions/fields are kept."""
    notes = []
    action = record.get('action')
    category = _category(action)
    if category == 'UNKNOWN':
        notes.append('unknown_action')
    kind = record.get('actorKind')
    if kind not in ACTOR_KINDS:
        notes.append('unknown_actor' if kind is None else 'unrecognized_actor_kind')
        kind = 'unknown'
    assurance = record.get('identityAssurance')
    if assurance not in ASSURANCES:
        assurance = 'unknown'
    outcome = record.get('outcome')
    if outcome not in OUTCOMES:
        notes.append('unrecognized_outcome' if outcome is not None else 'missing_outcome')
    occurred, offset = _time(record.get('occurredAt'))
    recorded, _ = _time(record.get('recordedAt'))
    for name, parsed in (('occurredAt', occurred), ('recordedAt', recorded)):
        if parsed is None:
            notes.append('bad_' + name)
    legacy = record.get('schemaVersion') is None or record.get('eventHash') is None
    if legacy:
        notes.append('legacy_record')
    targets = record.get('targetRefs')
    return {
        'eventId': record.get('eventId'),
        'streamId': record.get('streamId'),
        'sequence': record.get('sequence') if type(record.get('sequence')) is int else None,
        'action': action,
        'category': category,
        'actor': {'ref': record.get('actorRef'), 'kind': kind, 'assurance': assurance,
                  'label': 'unverified_claim'},
        'version': {key: record.get(key) for key in
                    ('baseSnapshotId', 'resultSnapshotId', 'expectedRevision', 'resultRevision', 'schemaVersion')},
        'targets': list(targets) if isinstance(targets, list) else ([] if targets is None else [targets]),
        'dates': {'occurredAtUtc': occurred, 'occurredOffset': offset, 'recordedAtUtc': recorded},
        'outcome': outcome,
        'replayInput': outcome == 'committed',
        'reason': record.get('reason'),
        'legacy': legacy,
        'notes': notes,
        'raw': deepcopy(record),
    }


def load(path):
    """Read a JSON Lines file without modifying it. Unparsable lines become diagnostics, not dropped silently."""
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError('History file exceeds size limit')
    events, diagnostics = [], []
    complete = True
    try:
        with path.open('rb') as stream:
            number = total = 0
            while True:
                line = stream.readline(MAX_BYTES - total + 1)
                if not line:
                    break
                number += 1
                total += len(line)
                if total > MAX_BYTES:
                    diagnostics.append({'line': number, 'code': 'size_limit'})
                    complete = False
                    break
                if not line.strip():
                    continue
                try:
                    record = json.loads(line.decode('utf-8'))
                except UnicodeDecodeError:
                    diagnostics.append({'line': number, 'code': 'invalid_utf8'})
                    complete = False
                    continue
                except ValueError:
                    diagnostics.append({'line': number, 'code': 'invalid_json'})
                    complete = False
                    continue
                if not isinstance(record, dict):
                    diagnostics.append({'line': number, 'code': 'not_an_object'})
                    complete = False
                    continue
                view = normalize(record)
                view['line'] = number
                events.append(view)
    except OSError:
        diagnostics.append({'code': 'read_error'})
        complete = False
    return {'events': events, 'diagnostics': diagnostics, 'complete': complete}


def verify_chain(events):
    """Report sequence gaps, previousHash and digest mismatches per stream (HIS-E06 candidates)."""
    problems, last = [], {}
    for view in events:
        raw = view['raw']
        if view['legacy'] and raw.get('eventHash') is None:
            continue
        stream, seq = view['streamId'], view['sequence']
        if not isinstance(stream, str) or not stream.strip() or type(seq) is not int or seq < 0:
            problems.append({'eventId': view['eventId'], 'code': 'invalid_stream_or_sequence'})
            continue
        prev = last.get(stream)
        if prev is not None:
            if seq is None or seq != prev[0] + 1:
                problems.append({'eventId': view['eventId'], 'code': 'sequence_gap'})
            if raw.get('previousHash') != prev[1]:
                problems.append({'eventId': view['eventId'], 'code': 'previous_hash_mismatch'})
        try:
            digest = canonical_digest(raw)
        except (ValueError, TypeError):
            digest = None
        if digest is None or raw.get('eventHash') != digest:
            problems.append({'eventId': view['eventId'], 'code': 'digest_mismatch'})
        last[stream] = (seq if seq is not None else -1, raw.get('eventHash'))
    return {'ok': not problems, 'problems': problems,
            'limits': 'Detects inconsistency only; tail truncation and full regeneration are not detectable without a trusted external checkpoint.'}


def render(events):
    """Read-only detail rows, including version and time distinctions and assurance limits."""
    rows = []
    for view in events:
        actor = view['actor']
        rows.append(' | '.join(str(x) for x in (
            view['dates']['occurredAtUtc'] or '?', view['category'], view['action'], view['outcome'],
            f"{actor['kind']}/{actor['label']}", ','.join(map(str, view['targets'])),
            'legacy' if view['legacy'] else '',
            'recordedAtUtc=' + str(view['dates']['recordedAtUtc'] or '?'),
            'occurredOffset=' + str(view['dates']['occurredOffset'] or '?'),
            'eventId=' + str(view['eventId']), 'streamId=' + str(view['streamId']),
            'sequence=' + str(view['sequence']),
            json.dumps(view['version'], ensure_ascii=False, sort_keys=True))))
    rows.append('Local claims only. Hash-chain consistency does not authenticate actors or detect tail truncation or full regeneration.')
    return '\n'.join(rows)
