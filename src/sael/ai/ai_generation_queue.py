"""REM-042 durable verification-generation queue (library; no model call, no Core/API wiring).

Persists docs/81 §7.3 generation targets over exploration_queue (candidate DDL, SQLite file) so a stop
mid-run, an expired lease or a stale snapshot never loses or double-counts a target. Valid candidates end
in `needs_review`; nothing is approved here. Timestamps are caller-supplied UTC strings.
"""
import json
from hashlib import sha256
from uuid import uuid4

import exploration_queue as q
from ai_verification_generation import (BATCH_LIMIT, MAX_ATTEMPTS, validate_candidate,
                                        validate_structured_candidate)

QueueError = q.QueueError


def process_window(conn, run_id, max_targets, respond, anchors, *, clock, lease_deadline, **options):
    """Process at most max_targets leases, then persist a pause for later resumption.

    Retries consume the window too. The caller supplies the provider and independent
    review callbacks through options; a window never grants approval.
    """
    if type(max_targets) is not int or max_targets < 1:
        raise ValueError('positive target window required')
    attempted = 0
    while attempted < max_targets:
        now = clock()
        keys = process_reviewed_batch(conn, run_id, uuid4().hex, now, lease_deadline(now), respond, anchors,
                                      clock=clock, limit=min(BATCH_LIMIT, max_targets - attempted), **options)
        if not keys:
            break
        attempted += len(keys)
    state = conn.execute('SELECT state FROM exploration_run WHERE run_id=?', (run_id,)).fetchone()
    if state is None:
        raise QueueError('Unknown run')
    progress = counts(conn, run_id)
    if not progress['partial'] and progress['enumerationComplete'] and state['state'] in ('queued', 'running', 'partial'):
        state = q.finalize(conn, run_id, clock())
    elif attempted == max_targets and state['state'] in ('queued', 'running', 'pausing', 'paused'):
        state = q.pause(conn, run_id, clock())
    else:
        state = state['state']
    return dict(attempted=attempted, state=state, counts=counts(conn, run_id))


def start_run(conn, run, keys, now, page_size=BATCH_LIMIT * 10):
    """Register or resume the exact frozen target sequence after a process stop."""
    if type(page_size) is not int or page_size < 1:
        raise ValueError('positive page size required')
    if not isinstance(keys, (list, tuple)) or any(not isinstance(k, str) or not k for k in keys) or len(set(keys)) != len(keys):
        raise ValueError('distinct nonempty target keys required')
    fingerprint = sha256(json.dumps(keys, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    frozen = json.dumps(dict(targetSequenceDigest=fingerprint), sort_keys=True)
    conn.execute('BEGIN IMMEDIATE')
    try:
        existing = conn.execute('SELECT * FROM exploration_run WHERE run_id=?', (run['runId'],)).fetchone()
        if existing:
            fields = {'project_id': 'projectId', 'snapshot_id': 'snapshotId', 'profile_id': 'profileId',
                      'plan_id': 'planId', 'plan_revision': 'planRevision', 'input_digest': 'inputDigest'}
            if (any(existing[col] != run[field] for col, field in fields.items()) or
                    existing['total'] != str(len(keys)) or existing['frozen_input_json'] != frozen or
                    existing['budget'] != run.get('budget', '1000000') or
                    existing['state'] in ('stale', 'canceled', 'failed')):
                raise QueueError('Generation run basis or target sequence changed')
            cursor, exhausted = int(existing['next_ordinal']), bool(existing['exhausted'])
        else:
            q.create_run(conn, dict(run, total=str(len(keys))), now)
            conn.execute('UPDATE exploration_run SET frozen_input_json=? WHERE run_id=?', (frozen, run['runId']))
            cursor, exhausted = 0, False
        conn.execute('COMMIT')
    except BaseException:
        conn.execute('ROLLBACK')
        raise
    if exhausted:
        return
    if not keys:
        q.save_page(conn, run['runId'], '0', [], '0', True, now)
    for start in range(cursor, len(keys), page_size):
        chunk = keys[start:start + page_size]
        q.save_page(conn, run['runId'], str(start), [(str(start + i), k) for i, k in enumerate(chunk)],
                    str(start + len(chunk)), start + len(chunk) == len(keys), now)


def counts(conn, run_id):
    p = q.progress(conn, run_id)
    items = p['items']
    done = items.get('needs_review', 0) + items.get('reviewed', 0)
    total = p['total']
    generated = valid = 0
    for (text,) in conn.execute(
            'SELECT detail_json FROM exploration_attempt WHERE run_id=? AND detail_json IS NOT NULL', (run_id,)):
        detail = json.loads(text)
        generated += detail.get('candidatesGenerated', 0)
        valid += detail.get('validCandidates', 0)
    stored = 0
    for (output,) in conn.execute("SELECT output_json FROM exploration_item WHERE run_id=? "
                                  "AND status IN ('needs_review','reviewed')", (run_id,)):
        data = json.loads(output or '[]')
        stored += len(data['records'] if isinstance(data, dict) else data)
    # validCandidates: passed format checks, over all attempts. candidatesValid: stored after independent review.
    return dict(targetsRegistered=sum(items.values()), enumerationComplete=p['exhausted'], targetsProcessed=done,
                unprocessed=None if total is None else int(total) - done, byState=items,
                generatedCandidates=generated, candidatesGenerated=generated, validCandidates=valid,
                candidatesValid=stored, humanApproved=items.get('reviewed', 0),
                obligationsSatisfied=None, partial=total is None or int(total) - done > 0)


def process_reviewed_batch(conn, run_id, token, now, lease_until, respond, anchors, *,
                           snapshot_id, profile_id, input_digest, generator_id, reviewer_id,
                           find_duplicates, review, clock, limit=BATCH_LIMIT, max_attempts=MAX_ATTEMPTS,
                           batch_budget=None, model_version=None, prompt_version=None):
    """Strict generation path. Store candidate, independent evidence and attempt diagnostics under the live lease."""
    if (not isinstance(generator_id, str) or not generator_id.strip() or
            not isinstance(reviewer_id, str) or not reviewer_id.strip() or
            generator_id.strip() == reviewer_id.strip()):
        raise ValueError('distinct generator and reviewer identities required')
    if type(limit) is not int or not 1 <= limit <= BATCH_LIMIT or type(max_attempts) is not int or max_attempts < 1:
        raise ValueError('invalid batch or retry limit')
    if batch_budget is not None and (type(batch_budget) is not int or batch_budget < 0):
        raise ValueError('invalid batch budget')
    run = conn.execute('SELECT snapshot_id,profile_id,input_digest FROM exploration_run WHERE run_id=?',
                       (run_id,)).fetchone()
    if not run or tuple(run) != (snapshot_id, profile_id, input_digest):
        raise QueueError('generation context does not match the registered run')
    if batch_budget is not None:
        limit = min(limit, batch_budget)
    leased = []
    for n in range(limit):
        item = q.acquire(conn, run_id, f'{token}-{n}', now, lease_until)
        if item is None:
            break
        leased.append(item)
    if not leased:
        return []
    try:
        responses = respond([i['targetKey'] for i in leased])
        if not isinstance(responses, dict):
            responses = {}
    except Exception:
        # Preserve the failure category without storing provider exception text or secrets.
        responses = {item['targetKey']: {'error': 'provider request failed'} for item in leased}
    for item in leased:
        key, records, rejections = item['targetKey'], [], []
        response = responses.get(key)
        generated = len(response) if isinstance(response, list) else 0
        valid = 0
        reason = 'missing or invalid response'
        if isinstance(response, dict) and ('refused' in response or 'error' in response):
            reason = 'refused: %s' % response['refused'] if 'refused' in response else 'failed: %s' % response['error']
        elif isinstance(response, list) and not response:
            reason = 'empty response'
        elif isinstance(response, list):
            reason = 'no valid candidate'
        for index, candidate in enumerate(response if isinstance(response, list) else ()):
            # Canonical patterns carry `kind`; checkpoint-form candidates do not.
            validate = (validate_structured_candidate if isinstance(candidate, dict) and 'kind' in candidate
                        else validate_candidate)
            try:
                errs = validate(candidate, key, anchors.get(key, set()))
            except (TypeError, ValueError, KeyError):
                errs = ['invalid candidate']
            if errs:
                rejections.append({'index': index, 'reasons': errs})
                continue
            if candidate.get('expectedOrigin') == 'TBD':
                rejections.append({'index': index, 'reasons': ['TBD expectation is not executable']})
                continue
            valid += 1
            try:
                duplicates = list(find_duplicates(candidate))
                checks = review({k: v for k, v in candidate.items() if k != 'selfEvaluation'})
            except Exception:
                rejections.append({'index': index, 'reasons': ['duplicate or independent review failed']})
                continue
            checked = ('sideEffect', 'retention', 'conditionInversion')
            if not isinstance(checks, dict) or any(checks.get(k) is False for k in checked):
                rejections.append({'index': index, 'reasons': ['independent review incomplete or rejected']})
                continue
            if not all(checks.get(k) is True for k in checked):
                rejections.append({'index': index, 'reasons': ['independent check unknown']})
                continue
            records.append({'candidate': candidate, 'duplicates': duplicates,
                            'independent': {'reviewer': reviewer_id, 'generator': generator_id,
                                            'checks': {k: checks[k] for k in (
                                                'sideEffect', 'retention', 'conditionInversion')}}})
        detail = json.dumps(dict(
            snapshotId=snapshot_id, profileId=profile_id, inputDigest=input_digest, generatorId=generator_id,
            reviewerId=reviewer_id, modelVersion=model_version, promptVersion=prompt_version,
            generatedCandidates=generated, candidatesGenerated=generated, validCandidates=valid,
            outputRef=dict(runId=run_id, targetKey=key, attempt=item['attempt']),
            outputDigest=sha256(json.dumps(response, sort_keys=True, ensure_ascii=False,
                                           default=str).encode()).hexdigest(),
            unrequestedResponses=len(set(responses) - {i['targetKey'] for i in leased}),
            diagnostics=sorted({r for entry in rejections for r in entry['reasons']}),
            rejections=rejections, reason=None if records else reason), sort_keys=True)
        try:
            if records:
                q.commit_item(conn, run_id, key, item['leaseToken'], 'needs_review', clock(),
                              json.dumps({'records': records, 'inputDigest': input_digest,
                                          'snapshotId': snapshot_id, 'profileId': profile_id}, sort_keys=True),
                              detail, validated_context=(snapshot_id, profile_id, input_digest, key))
            else:
                ended = clock()
                q.commit_item(conn, run_id, key, item['leaseToken'], 'failed', ended,
                              json.dumps({'reason': reason}), detail)
                if item['attempt'] < max_attempts:
                    q.retry(conn, run_id, key, ended)
        except QueueError:
            pass  # Expired or invalidated leases cannot publish.
    return [i['targetKey'] for i in leased]
