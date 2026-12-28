"""REM-042 durable verification-generation queue (library; no model call, no Core/API wiring).

Persists docs/81 §7.3 generation targets over exploration_queue (candidate DDL, SQLite file) so a stop
mid-run, an expired lease or a stale snapshot never loses or double-counts a target. Valid candidates end
in `needs_review`; nothing is approved here. Timestamps are caller-supplied UTC strings.
"""
import json
from hashlib import sha256

import exploration_queue as q
from ai_verification_generation import BATCH_LIMIT, MAX_ATTEMPTS, validate_candidate

QueueError = q.QueueError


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


def process_batch(conn, run_id, token, now, lease_until, respond, anchors, max_attempts=MAX_ATTEMPTS, limit=BATCH_LIMIT):
    """Lease up to `limit` targets, call respond(keys) -> {key: [candidates] | {'refused'|'error': why}}.

    A target without a valid candidate is committed failed and re-queued until max_attempts.
    Returns the processed keys.
    """
    if type(limit) is not int or not 1 <= limit <= BATCH_LIMIT or type(max_attempts) is not int or max_attempts < 1:
        raise ValueError('invalid batch or retry limit')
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
        responses = {}  # Do not persist provider exception details or credentials.
    for item in leased:
        key = item['targetKey']
        resp = responses.get(key)
        reason, good = None, []
        if resp is None:
            reason = 'missing from model response'
        elif isinstance(resp, dict) and ('refused' in resp or 'error' in resp):
            reason = 'refused: %s' % resp['refused'] if 'refused' in resp else 'failed: %s' % resp['error']
        elif not isinstance(resp, list) or not resp:
            reason = 'empty response'
        else:
            bad = set()
            for c in resp:
                errs = validate_candidate(c, key, anchors.get(key, set()))
                bad.update(errs)
                if not errs:
                    good.append(c)
            if not good:
                reason = 'no valid candidate: ' + '; '.join(sorted(bad))
        try:
            if good:
                q.commit_item(conn, run_id, key, item['leaseToken'], 'needs_review', now, json.dumps(good, sort_keys=True))
            else:
                q.commit_item(conn, run_id, key, item['leaseToken'], 'failed', now, json.dumps({'reason': reason}))
                if item['attempt'] < max_attempts:
                    q.retry(conn, run_id, key, now)
        except QueueError:
            pass  # lease lost or run stale: the late result changes nothing
    return [i['targetKey'] for i in leased]


def counts(conn, run_id):
    p = q.progress(conn, run_id)
    done = p['items'].get('needs_review', 0) + p['items'].get('reviewed', 0)
    total = p['total']
    generated = valid = 0
    for row in conn.execute('SELECT detail_json FROM exploration_attempt WHERE run_id=? AND detail_json IS NOT NULL',
                            (run_id,)):
        detail = json.loads(row['detail_json'])
        generated += detail.get('generatedCandidates', 0)
        valid += detail.get('validCandidates', 0)
    return dict(targetsRegistered=sum(p['items'].values()), enumerationComplete=p['exhausted'], targetsProcessed=done,
                unprocessed=None if total is None else int(total) - done, byState=p['items'],
                generatedCandidates=generated, validCandidates=valid, humanApproved=p['items'].get('reviewed', 0),
                obligationsSatisfied=None, partial=total is None or int(total) - done > 0)


def process_reviewed_batch(conn, run_id, token, now, lease_until, respond, anchors, *,
                           snapshot_id, profile_id, input_digest, generator_id, reviewer_id,
                           find_duplicates, review, clock, limit=BATCH_LIMIT, max_attempts=MAX_ATTEMPTS,
                           batch_budget=None, model_version=None, prompt_version=None):
    """Strict generation path. Store candidate and independent evidence together under the live lease."""
    if not generator_id or not reviewer_id or generator_id == reviewer_id:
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
        responses = {}
    for item in leased:
        key, records, reason = item['targetKey'], [], 'missing or invalid response'
        response = responses.get(key)
        generated = len(response) if isinstance(response, list) else 0
        valid = 0
        diagnostics = []
        if isinstance(response, dict) and ('refused' in response or 'error' in response):
            reason = 'provider refused' if 'refused' in response else 'provider failed'
        for candidate in response if isinstance(response, list) else ():
            from ai_verification_generation import validate_structured_candidate
            try:
                problems = validate_structured_candidate(candidate, key, anchors.get(key, set()))
            except (TypeError, ValueError, KeyError):
                problems = ['invalid candidate']
            if problems or not isinstance(candidate, dict) or candidate.get('expectedOrigin') == 'TBD':
                reason = 'candidate validation failed'
                diagnostics.extend(problems or ['expectation is TBD'])
                continue
            valid += 1
            try:
                duplicates = list(find_duplicates(candidate))
                checks = review({k: v for k, v in candidate.items() if k != 'selfEvaluation'})
                if not isinstance(checks, dict) or not all(checks.get(k) is True for k in (
                        'sideEffect', 'retention', 'conditionInversion')):
                    reason = 'independent review incomplete or rejected'
                    continue
                records.append({'candidate': candidate, 'duplicates': duplicates,
                                'independent': {'reviewer': reviewer_id, 'generator': generator_id,
                                                'checks': {k: checks[k] for k in (
                                                    'sideEffect', 'retention', 'conditionInversion')}}})
            except Exception:
                reason = 'duplicate or independent review failed'
        detail = dict(snapshotId=snapshot_id, profileId=profile_id, inputDigest=input_digest,
                      generatorId=generator_id, reviewerId=reviewer_id, modelVersion=model_version,
                      promptVersion=prompt_version, generatedCandidates=generated, validCandidates=valid,
                      outputRef=dict(runId=run_id, targetKey=key, attempt=item['attempt']),
                      unrequestedResponses=len(set(responses) - {i['targetKey'] for i in leased}),
                      diagnostics=sorted(set(diagnostics)), reason=None if records else reason)
        try:
            if records:
                q.commit_item(conn, run_id, key, item['leaseToken'], 'needs_review', clock(),
                              json.dumps({'records': records, 'inputDigest': input_digest,
                                          'snapshotId': snapshot_id, 'profileId': profile_id}, sort_keys=True),
                              json.dumps(detail, sort_keys=True))
            else:
                ended = clock()
                q.commit_item(conn, run_id, key, item['leaseToken'], 'failed', ended, json.dumps({'reason': reason}),
                              json.dumps(detail, sort_keys=True))
                if item['attempt'] < max_attempts:
                    q.retry(conn, run_id, key, ended)
        except QueueError:
            pass  # Expired or invalidated leases cannot publish.
    return [i['targetKey'] for i in leased]
