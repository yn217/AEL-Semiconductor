"""Persistent, source-bound review obligations for SEC-018."""
import json
import time

import extraction_review as review
import ai_task_planner as planner

SCHEMA = '''
CREATE TABLE IF NOT EXISTS gap_review_plans (id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_rechecks (id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS gap_review_rechecks_plan ON gap_review_rechecks(plan_id);
CREATE TABLE IF NOT EXISTS gap_review_inputs (id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_results (id TEXT PRIMARY KEY, input_digest TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_result_actors (id TEXT PRIMARY KEY, actor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_result_times (id TEXT PRIMARY KEY, recorded_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_order (seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, ref TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS gap_review_order_ref ON gap_review_order(kind,ref,seq);
CREATE TABLE IF NOT EXISTS gap_review_findings (id TEXT PRIMARY KEY, obligation_id TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_history (seq INTEGER PRIMARY KEY AUTOINCREMENT, finding_id TEXT NOT NULL,
 actor TEXT NOT NULL, reason TEXT NOT NULL, at REAL NOT NULL, body TEXT NOT NULL);
'''


def load_plan(db, plan_id):
    row = db.execute('SELECT body FROM gap_review_plans WHERE id=?', (plan_id,)).fetchone()
    if not row:
        raise ValueError('review plan unavailable')
    plan = json.loads(row[0])
    plan['obligations'].extend(json.loads(r[0]) for r in db.execute(
        'SELECT body FROM gap_review_rechecks WHERE plan_id=? ORDER BY id', (plan_id,)))
    return plan


def create_recheck(db, plan, finding_id, actor):
    row = db.execute('SELECT body,obligation_id FROM gap_review_findings WHERE id=?', (finding_id,)).fetchone()
    if not row:
        raise ValueError('finding unavailable')
    finding = json.loads(row[0])
    original = next((o for o in plan['obligations'] if o['reviewObligationId'] == row[1]), None)
    if not original or finding['state'] != 'RECHECK_PENDING' or not finding.get('fixCandidateDigest'):
        raise ValueError('finding is not awaiting recheck')
    if actor == finding.get('fixer'):
        raise ValueError('fixer cannot recheck')
    ident = 'REV-' + planner.digest([plan['id'], finding_id, finding['fixCandidateDigest'],
                                     finding['fixProposedAt']])[:24]
    obligation = dict(original, reviewObligationId=ident, mode='REVERSE_REVIEW',
                      exemptReason=None, recheckFindingId=finding_id)
    db.execute('INSERT OR IGNORE INTO gap_review_rechecks VALUES (?,?,?)',
               (ident, plan['id'], json.dumps(obligation, ensure_ascii=False)))
    return obligation


def create_plan(db, shard, policy, actor):
    """Create a deterministic plan from every expected source, including unextracted sources."""
    if not actor or not isinstance(policy, dict):
        raise ValueError('actor and review policy required')
    plan = shard['plan']
    expected = plan['expected']
    refs = sorted((e['occurrenceId'], e['perspectiveId'], e['revision']) for e in expected)
    result_rows = [list(r) for r in db.execute('SELECT task_id,key,digest FROM results ORDER BY task_id,key')]
    basis = dict(scopeDigest=plan['scopeDigest'], snapshotId=plan['snapshotId'], profileId=plan['profileId'],
                 expectedDigest=planner.digest(refs), resultsDigest=planner.digest(result_rows), policy=policy)
    plan_id = 'GAP-' + planner.digest(basis)[:24]
    obligations = []
    for occurrence, perspective, revision in refs:
        for ob in review.generate_obligations([dict(occurrenceId=occurrence)], policy, basis['resultsDigest']):
            ob.update(extractionPerspectiveId=perspective, extractionPerspectiveRevision=revision)
            ob['reviewObligationId'] = 'REV-' + planner.digest([plan_id, occurrence, perspective, revision,
                ob['mode'], ob['reviewPerspectiveId']])[:24]
            obligations.append(ob)
    body = dict(id=plan_id, basis=basis, obligations=obligations, createdBy=actor)
    db.executescript(SCHEMA)
    db.execute('INSERT OR IGNORE INTO gap_review_plans VALUES (?,?)', (plan_id, json.dumps(body, ensure_ascii=False)))
    return body


def prepare_input(db, plan_id, obligation_id, source, requirements=(), context=(), recheck=None, prior=None):
    plan = load_plan(db, plan_id)
    ob = next((o for o in plan['obligations'] if o['reviewObligationId'] == obligation_id), None)
    if not ob or ob['exemptReason']:
        raise ValueError('review obligation unavailable')
    if not isinstance(source, dict) or source.get('occurrenceId') != ob['occurrenceId'] or not source.get('digest'):
        raise ValueError('source binding required')
    stage = ob.get('reviewStage', 'BLIND')
    if stage == 'COMPARE' and prior is None:
        raise ValueError('blind result required before comparison')
    package = review.build_input(ob, source, requirements=requirements, context=context, prior=prior, stage=stage)
    if recheck is not None:
        if ob['mode'] == 'BLIND_REVIEW':
            raise ValueError('fix verification requires a non-blind review')
        package['fixReview'] = recheck
        package['inputDigest'] = review.digest({k: v for k, v in package.items() if k != 'inputDigest'})
    if not review.check_blind_isolation(package):
        raise ValueError('blind input contains prior results')
    package['isolation'] = 'UNVERIFIED' if ob['mode'] == 'BLIND_REVIEW' else 'NOT_APPLICABLE'
    existing = db.execute('SELECT body FROM gap_review_inputs WHERE id=?', (obligation_id,)).fetchone()
    if existing and json.loads(existing[0])['inputDigest'] != package['inputDigest']:
        raise ValueError('review input already fixed')
    db.execute('INSERT OR IGNORE INTO gap_review_inputs VALUES (?,?,?)',
               (obligation_id, plan_id, json.dumps(package, ensure_ascii=False)))
    return package


def action(root, shard, db, operation, actor, reason, payload):
    import planner_workbench as wb
    import run_workbench as runs
    from security_confidentiality import check_relative_path

    if not isinstance(payload, dict):
        raise ValueError('review parameters required')
    db.executescript(SCHEMA)
    if operation == 'gap-create':
        plan = create_plan(db, shard, payload['policy'], actor)
        return dict(id=plan['id'], expected=len(plan['obligations']))
    plan = load_plan(db, payload.get('planId'))
    current = planner.digest([list(r) for r in db.execute('SELECT task_id,key,digest FROM results ORDER BY task_id,key')])
    stale = plan['basis']['scopeDigest'] != shard['plan']['scopeDigest'] or plan['basis']['resultsDigest'] != current
    if operation == 'gap-page':
        offset, limit = payload.get('offset', 0), payload.get('limit', 50)
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('invalid page')
        statuses = {r[0]: json.loads(r[1])['result'] for r in db.execute('SELECT id,body FROM gap_review_results')}
        plan_ids = {o['reviewObligationId'] for o in plan['obligations']}
        finding_rows = [r for r in db.execute('SELECT id,obligation_id,body FROM gap_review_findings ORDER BY id')
                        if r[1] in plan_ids]
        all_findings = [json.loads(r[2]) for r in finding_rows]
        counts_by_mode = {}
        for obligation in plan['obligations']:
            counts = counts_by_mode.setdefault(obligation['mode'], dict(expected=0, returned=0, exempt=0))
            if obligation['exemptReason']:
                counts['exempt'] += 1
            else:
                counts['expected'] += 1
                counts['returned'] += int(obligation['reviewObligationId'] in statuses)
        return dict(id=plan['id'], stale=stale, total=len(plan['obligations']),
                    metrics=dict(byMode=counts_by_mode, findings=len(all_findings),
                        resolved=sum(f['state'] == 'RESOLVED' for f in all_findings),
                        unresolved=sum(f['state'] not in ('RESOLVED', 'REJECTED') for f in all_findings)),
                    obligations=[dict(o, state=statuses.get(o['reviewObligationId'], 'UNPROCESSED'))
                                 for o in plan['obligations'][offset:offset + limit]],
                    findings=[dict(id=r[0], obligationId=r[1], **json.loads(r[2])) for r in finding_rows[:100]])
    if stale:
        raise ValueError('review plan is stale')
    if operation == 'gap-recheck':
        obligation = create_recheck(db, plan, payload['findingId'], actor)
        return dict(obligationId=obligation['reviewObligationId'])
    if operation == 'gap-negative-compare':
        original = next((o for o in plan['obligations'] if o['reviewObligationId'] == payload.get('obligationId')), None)
        if not original or original['mode'] != 'NEGATIVE_REVIEW' or original.get('reviewStage', 'BLIND') != 'BLIND':
            raise ValueError('blind negative review required')
        row = db.execute('SELECT body FROM gap_review_results WHERE id=?', (original['reviewObligationId'],)).fetchone()
        if not row:
            raise ValueError('record blind result before comparison')
        ident = 'REV-' + planner.digest([plan['id'], original['reviewObligationId'], 'COMPARE'])[:24]
        comparison = dict(original, reviewObligationId=ident, reviewStage='COMPARE',
                          blindObligationId=original['reviewObligationId'], exemptReason=None)
        db.execute('INSERT OR IGNORE INTO gap_review_rechecks VALUES (?,?,?)',
                   (ident, plan['id'], json.dumps(comparison, ensure_ascii=False)))
        return dict(obligationId=ident)
    if operation == 'gap-transition':
        return transition(db, payload['findingId'], payload['state'], actor, reason,
                          recheck_id=payload.get('recheckObligationId'), plan=plan,
                          fix_candidate=payload.get('fixCandidate'))
    ident = payload.get('obligationId')
    ob = next((o for o in plan['obligations'] if o['reviewObligationId'] == ident), None)
    if not ob:
        raise ValueError('review obligation unavailable')
    ref = shard['occurrenceRefs'].get(ob['occurrenceId']) or {}
    path = check_relative_path(root, '.sael/coverage/identity.sqlite3')
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, '.sael/coverage/identity.sqlite3' + suffix)
    identity = wb.readonly(path)
    try:
        source = identity.execute('SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?',
                                  (ob['occurrenceId'], ref.get('digest'))).fetchone()
    finally:
        identity.close()
    if not source or source[0] is None or ref.get('status') != 'available':
        raise ValueError('source unavailable')
    locator = runs.locator_ref(ob['occurrenceId'], ref)
    source_data = dict(occurrenceId=ob['occurrenceId'], digest=ref['digest'], text=source[0], locatorRef=locator,
                       extractionPerspectiveId=ob['extractionPerspectiveId'],
                       extractionPerspectiveRevision=ob['extractionPerspectiveRevision'])
    if operation == 'gap-input':
        requirements = []
        negative_decisions = []
        for result in db.execute('SELECT payload FROM results'):
            record = json.loads(result[0]).get('outputRecord') or {}
            if record.get('occurrenceId') == ob['occurrenceId'] and record.get('perspectiveId') == ob['extractionPerspectiveId']:
                requirements.extend(record.get('requirements', []))
                if record.get('disposition') in ('NO_REQUIREMENT', 'NOT_APPLICABLE'):
                    negative_decisions.append(record)
        context = []
        for target in ref.get('requires', []):
            related = shard['occurrenceRefs'].get(target['occurrenceId']) or {}
            if related.get('status') != 'available':
                if target.get('required'):
                    raise ValueError('required review context unavailable')
                continue
            identity = wb.readonly(path)
            try:
                row = identity.execute('SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?',
                                       (target['occurrenceId'], related.get('digest'))).fetchone()
            finally:
                identity.close()
            if not row or row[0] is None:
                if target.get('required'):
                    raise ValueError('required review context unavailable')
                continue
            context.append(dict(occurrenceId=target['occurrenceId'], digest=related['digest'], text=row[0],
                                locatorRef=runs.locator_ref(target['occurrenceId'], related)))
        fix = None
        recheck_finding_id = ob.get('recheckFindingId')
        if payload.get('recheckFindingId') and payload['recheckFindingId'] != recheck_finding_id:
            raise ValueError('recheck obligation required')
        if recheck_finding_id:
            row = db.execute('SELECT body,obligation_id FROM gap_review_findings WHERE id=?',
                             (recheck_finding_id,)).fetchone()
            if not row:
                raise ValueError('finding unavailable')
            finding = json.loads(row[0])
            original = next((o for o in plan['obligations'] if o['reviewObligationId'] == row[1]), None)
            if finding['state'] != 'RECHECK_PENDING' or not original or any(original[k] != ob[k] for k in
                    ('occurrenceId', 'extractionPerspectiveId', 'extractionPerspectiveRevision')):
                raise ValueError('finding is not awaiting this related review')
            fix = dict(findingId=recheck_finding_id, finding=finding['finding'],
                       description=finding['fixDescription'], candidate=finding['fixCandidate'],
                       candidateDigest=finding['fixCandidateDigest'], proposedAt=finding['fixProposedAt'])
        prior = None
        if ob.get('reviewStage') == 'COMPARE':
            row = db.execute('SELECT body FROM gap_review_results WHERE id=?', (ob['blindObligationId'],)).fetchone()
            if not row:
                raise ValueError('blind result unavailable')
            prior = [dict(blindResult=json.loads(row[0]), negativeDecisions=negative_decisions)]
        return prepare_input(db, plan['id'], ident, source_data, requirements=requirements, context=context,
                             recheck=fix, prior=prior)
    if operation == 'gap-submit':
        row = db.execute('SELECT body FROM gap_review_inputs WHERE id=? AND plan_id=?', (ident, plan['id'])).fetchone()
        if not row:
            raise ValueError('review input unavailable')
        package = json.loads(row[0])
        if package['source'] != source_data:
            raise ValueError('source changed')
        result = payload['result']
        evidence = {locator} | {c['locatorRef'] for c in package.get('context', []) if c.get('locatorRef')}
        return dict(status=record_result(db, ob, package, result, evidence, actor=actor))
    raise ValueError('unknown review operation')


def record_result(db, obligation, package, result, evidence_ids, actor=None):
    ident = obligation['reviewObligationId']
    errors = review.validate_result(result, {ident: obligation}, {ident: package['inputDigest']}, set(evidence_ids))
    if errors:
        raise ValueError('; '.join(errors))
    raw = json.dumps(result, sort_keys=True, ensure_ascii=False)
    previous = db.execute('SELECT body FROM gap_review_results WHERE id=?', (ident,)).fetchone()
    if previous:
        if previous[0] != raw:
            raise ValueError('conflicting review result')
        return 'UNCHANGED'
    db.execute('BEGIN IMMEDIATE')
    try:
        db.execute('INSERT INTO gap_review_results VALUES (?,?,?)', (ident, package['inputDigest'], raw))
        if actor:
            db.execute('INSERT INTO gap_review_result_actors VALUES (?,?)', (ident, actor))
        db.execute('INSERT INTO gap_review_result_times VALUES (?,?)', (ident, time.time()))
        db.execute('INSERT INTO gap_review_order(kind,ref) VALUES (?,?)', ('RESULT_RECORDED', ident))
        for finding in result.get('findings', []):
            fid = 'FIND-' + planner.digest([ident, finding['localFindingId']])[:24]
            body = dict(state='OPEN', finding=finding, fixer=None, rechecker=None,
                        classification=review.classify_finding(finding))
            db.execute('INSERT INTO gap_review_findings VALUES (?,?,?)', (fid, ident, json.dumps(body, ensure_ascii=False)))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return 'SAVED'


def transition(db, finding_id, state, actor, reason, recheck_id=None, plan=None, fix_candidate=None):
    if not actor or not reason:
        raise ValueError('actor and reason required')
    db.execute('BEGIN IMMEDIATE')
    try:
        row = db.execute('SELECT body,obligation_id FROM gap_review_findings WHERE id=?', (finding_id,)).fetchone()
        if not row:
            raise ValueError('finding unavailable')
        ledger = review.Ledger()
        ledger.findings[finding_id] = json.loads(row[0])
        if plan is not None and not any(o['reviewObligationId'] == row[1] for o in plan['obligations']):
            raise ValueError('finding belongs to a different review plan')
        if state == 'FIX_PROPOSED' and (not isinstance(fix_candidate, dict) or
                not isinstance(fix_candidate.get('statement'), str) or not fix_candidate['statement'].strip()):
            raise ValueError('concrete draft candidate required')
        if state == 'RESOLVED':
            if not plan or not recheck_id or recheck_id == row[1]:
                raise ValueError('independent related recheck required')
            original = next((o for o in plan['obligations'] if o['reviewObligationId'] == row[1]), None)
            other = next((o for o in plan['obligations'] if o['reviewObligationId'] == recheck_id), None)
            if not original or not other or any(original[k] != other[k] for k in
                    ('occurrenceId', 'extractionPerspectiveId', 'extractionPerspectiveRevision')):
                raise ValueError('recheck must cover the same source and extraction perspective')
            check = db.execute('SELECT r.body,a.actor,t.recorded_at FROM gap_review_results r '
                               'JOIN gap_review_result_actors a ON a.id=r.id '
                               'JOIN gap_review_result_times t ON t.id=r.id WHERE r.id=?', (recheck_id,)).fetchone()
            if not check or json.loads(check[0]).get('result') != 'NO_FINDING' or check[1] != actor:
                raise ValueError('accepted NO_FINDING from rechecker required')
            proposed = ledger.findings[finding_id]
            result_order = db.execute('SELECT seq FROM gap_review_order WHERE kind=? AND ref=? ORDER BY seq DESC LIMIT 1',
                                      ('RESULT_RECORDED', recheck_id)).fetchone()
            if proposed.get('fixProposedSequence') is not None:
                after_fix = bool(result_order and result_order[0] > proposed['fixProposedSequence'])
            else:
                # Older databases have no ordering events. Preserve the strict
                # timestamp check for those records rather than assuming order.
                after_fix = bool(proposed.get('fixProposedAt') and check[2] > proposed['fixProposedAt'])
            if not after_fix:
                raise ValueError('recheck must be recorded after the proposed fix')
            inp = db.execute('SELECT body FROM gap_review_inputs WHERE id=?', (recheck_id,)).fetchone()
            fix = json.loads(inp[0]).get('fixReview') if inp else None
            if not fix or fix.get('findingId') != finding_id or fix.get('proposedAt') != ledger.findings[finding_id]['fixProposedAt'] or \
                    fix.get('candidateDigest') != ledger.findings[finding_id].get('fixCandidateDigest'):
                raise ValueError('recheck input must include the current proposed fix')
            ledger.findings[finding_id]['recheckObligationId'] = recheck_id
        ledger.move(finding_id, state, actor, reason)
        body = ledger.findings[finding_id]
        if state == 'FIX_PROPOSED':
            body['fixProposedAt'] = time.time()
            body['fixProposedSequence'] = db.execute('INSERT INTO gap_review_order(kind,ref) VALUES (?,?)',
                                                     ('FIX_PROPOSED', finding_id)).lastrowid
            body['fixDescription'] = reason
            body['fixCandidate'] = fix_candidate
            body['fixCandidateDigest'] = planner.digest(fix_candidate)
        db.execute('UPDATE gap_review_findings SET body=? WHERE id=?', (json.dumps(body, ensure_ascii=False), finding_id))
        db.execute('INSERT INTO gap_review_history(finding_id,actor,reason,at,body) VALUES (?,?,?,?,?)',
                   (finding_id, actor, reason, time.time(), json.dumps(body, ensure_ascii=False)))
        db.commit()
        return body
    except BaseException:
        db.rollback()
        raise
