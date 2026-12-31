"""Human decisions for immutable, structurally validated AI task results."""
import json
import time

from sael.ai.ai_task_planner import digest
from sael.review import human_review as review, human_review_store as store
from sael.verification.run_ledger import digest_of


def _rule(pol):
    rule = pol['families'].get('AI_RESULT')
    if (not isinstance(rule, dict) or rule.get('kind') not in review.KINDS
            or not isinstance(rule.get('roles'), list) or not rule['roles']
            or not isinstance(rule.get('evidence', []), list)
            or type(rule.get('decisions', 1)) is not int or rule.get('decisions', 1) < 1):
        raise ValueError('explicit AI_RESULT review policy required')
    return rule


def _review_policy_digest(pol, target):
    # Registering another target's author must not invalidate unrelated reviews.
    author = pol.get('targetAuthors', {}).get(target)
    return digest([{k: v for k, v in pol.items() if k != 'targetAuthors'}, author])


def _target(root, ledger, task_id, key):
    if not isinstance(key, str) or not key:
        raise ValueError('result key required')
    row = ledger.db.execute('''SELECT r.digest,r.payload,r.attempt_id,t.plan_id,p.digest AS plan_digest
        FROM results r JOIN tasks t ON t.task_id=r.task_id JOIN plans p ON p.plan_id=t.plan_id
        WHERE r.task_id=? AND r.key=?''', (task_id, key)).fetchone()
    if not row or digest_of(row['payload']) != row['digest']:
        raise ValueError('current committed result required')
    checks = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='structured_checks'").fetchone()
    if not checks or not ledger.db.execute('SELECT 1 FROM structured_checks WHERE attempt=?',
                                           (row['attempt_id'],)).fetchone():
        raise ValueError('structured validation evidence required')
    payload = json.loads(row['payload'])
    if not isinstance(payload, dict) or not payload.get('outputRecord'):
        raise ValueError('structured result required')
    pol, _ = store.policy(root)
    rule = _rule(pol)
    target = digest(['AI_RESULT', row['plan_id'], row['plan_digest'], task_id, key, row['digest']])
    present = ['VALIDATED_RESULT']
    if payload.get('evidence'):
        present.append('SOURCE_REFS')
    base = review.make_obligation(id=target, target_id=key, target_revision=row['digest'],
        review_kind=rule['kind'], scope=row['plan_id'], policy_revision=_review_policy_digest(pol, target),
        required_roles=rule['roles'], required_evidence=rule.get('evidence', []), evidence_present=present,
        expected_decisions=rule.get('decisions', 1), author=pol.get('targetAuthors', {}).get(target))
    return base, pol


def approval_summary(root, ledger, plan_id):
    """Count current policy-bound approvals in bounded batches. Missing evidence stays unknown."""
    try:
        pol, pd = store.policy(root)
        _rule(pol)
    except ValueError:
        return None
    db = ledger.db
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                      "AND name IN ('structured_checks','ai_result_reviews')")}
    if tables != {'structured_checks', 'ai_result_reviews'}:
        return dict(approved=0, excluded=0, evidence='NO_REVIEW_RECORDS')
    cursor = db.execute('''SELECT r.task_id,r.key,r.digest,r.payload FROM results r
        JOIN tasks t ON t.task_id=r.task_id JOIN structured_checks c ON c.attempt=r.attempt_id
        WHERE t.plan_id=?''', (plan_id,))
    plan = db.execute('SELECT digest FROM plans WHERE plan_id=?', (plan_id,)).fetchone()
    if not plan:
        raise ValueError('unknown plan')
    approved = 0
    while batch := cursor.fetchmany(400):
        ids = []
        for row in batch:
            if digest_of(row['payload']) != row['digest']:
                continue
            target = digest(['AI_RESULT', plan_id, plan[0], row['task_id'], row['key'], row['digest']])
            if pol.get('targetAuthors', {}).get(target):
                ids.append(digest([target, _review_policy_digest(pol, target)]))
        if ids:
            marks = ','.join('?' for _ in ids)
            latest = db.execute('''SELECT a.body FROM ai_result_reviews a JOIN
                (SELECT target,MAX(version) v FROM ai_result_reviews WHERE target IN (''' + marks + ''')
                 GROUP BY target) b ON a.target=b.target AND a.version=b.v''', ids)
            approved += sum(json.loads(r[0])['state'] == 'APPROVED' for r in latest)
    if store.policy(root)[1] != pd:
        raise ValueError('review policy changed during assessment')
    return dict(approved=approved, excluded=0, evidence='POLICY_BOUND_REVIEWS')


def closure(root, ledger, plan_id, *, actor, reason, preview=None, commit=False):
    """Close only a fully processed and currently human-approved plan."""
    if not isinstance(actor, str) or not isinstance(reason, str) or not reason.strip():
        raise ValueError('reviewer and reason required')
    with ledger._tx():
        pol, policy_digest = store.policy(root)
        if 'PLAN_CLOSER' not in pol['actors'].get(actor, []) or actor.upper().startswith('AI'):
            raise ValueError('plan closure role required')
        result = ledger.plan_completion_preview(plan_id, limit=1)
        approvals = approval_summary(root, ledger, plan_id)
        eligible = (result['state'] in ('ACTIVE', 'PAUSED') and result['readyForReview']
                    and approvals is not None and approvals['approved'] == result['expected'])
        token = digest([plan_id, result['digest'], result['state'], result['expected'], result['processed'],
                        result['taskStates'], approvals, policy_digest, actor, reason])
        if not commit:
            return dict(eligible=eligible, previewDigest=token)
        if not eligible or preview != token:
            raise ValueError('plan closure conditions changed or incomplete')
        if store.policy(root)[1] != policy_digest:
            raise ValueError('review policy changed')
        ledger.db.execute("UPDATE plans SET state='CLOSED' WHERE plan_id=?", (plan_id,))
        ledger._event(None, 'PLAN_CLOSED', dict(plan=plan_id, actor=actor, reason=reason, preview=token))
        return dict(closed=True)


def _history(db, target):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='ai_result_reviews'").fetchone():
        return []
    return db.execute('SELECT version,body FROM ai_result_reviews WHERE target=? ORDER BY version',
                      (target,)).fetchall()


def inspect(root, ledger, task_id, key):
    base, _ = _target(root, ledger, task_id, key)
    current = store.replay(base, _history(ledger.db, digest([base.id, base.policy_revision])))
    return dict(target=base.id, revision=base.target_revision, state=current.state, version=current.version,
                authorKnown=bool(base.author), missingEvidence=current.missing_evidence,
                requiredRoles=current.required_roles, policyDigest=base.policy_revision)


def decide(root, ledger, task_id, key, *, actor, decision, reason, version, request_key, preview=None, commit=False):
    if type(commit) is not bool or not isinstance(reason, str) or not reason.strip():
        raise ValueError('explicit review reason required')
    if not isinstance(actor, str) or not isinstance(request_key, str) or not request_key.strip():
        raise ValueError('reviewer and request key required')
    with ledger._tx():
        base, pol = _target(root, ledger, task_id, key)
        roles = pol['actors'].get(actor)
        if not isinstance(roles, list) or not base.author:
            raise ValueError('registered reviewer and target author required')
        token = digest([base.id, base.policy_revision, actor, decision, reason, version, request_key])
        history_id = digest([base.id, base.policy_revision])
        current = store.replay(base, _history(ledger.db, history_id))
        updated, applied = review.apply_decision(current, dict(decision=decision, actor=actor, reason=reason),
            actor_roles=roles, idempotency_key=request_key, expected_version=version, now=time.time())
        if not commit:
            return dict(previewDigest=token, state=updated.state, version=updated.version)
        if preview != token:
            raise ValueError('review preview changed')
        if applied:
            ledger.db.execute('''CREATE TABLE IF NOT EXISTS ai_result_reviews (
                target TEXT NOT NULL, version INTEGER NOT NULL, request_key TEXT UNIQUE NOT NULL,
                body TEXT NOT NULL, PRIMARY KEY(target,version))''')
            body = dict(key=request_key, state=updated.state, record=updated.decisions[-1], preview=token)
            ledger.db.execute('INSERT INTO ai_result_reviews VALUES (?,?,?,?)',
                              (history_id, updated.version, request_key, json.dumps(body, sort_keys=True)))
        return dict(applied=applied, state=updated.state, version=updated.version)
