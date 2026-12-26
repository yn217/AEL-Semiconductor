"""Persistent, source-bound review obligations for SEC-018."""
import json
import time

import extraction_review as review
import ai_task_planner as planner

SCHEMA = '''
CREATE TABLE IF NOT EXISTS gap_review_plans (id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_inputs (id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_results (id TEXT PRIMARY KEY, input_digest TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_findings (id TEXT PRIMARY KEY, obligation_id TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gap_review_history (seq INTEGER PRIMARY KEY AUTOINCREMENT, finding_id TEXT NOT NULL,
 actor TEXT NOT NULL, reason TEXT NOT NULL, at REAL NOT NULL, body TEXT NOT NULL);
'''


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


def prepare_input(db, plan_id, obligation_id, source, requirements=(), context=()):
    row = db.execute('SELECT body FROM gap_review_plans WHERE id=?', (plan_id,)).fetchone()
    if not row:
        raise ValueError('review plan unavailable')
    plan = json.loads(row[0])
    ob = next((o for o in plan['obligations'] if o['reviewObligationId'] == obligation_id), None)
    if not ob or ob['exemptReason']:
        raise ValueError('review obligation unavailable')
    if not isinstance(source, dict) or source.get('occurrenceId') != ob['occurrenceId'] or not source.get('digest'):
        raise ValueError('source binding required')
    package = review.build_input(ob, source, requirements=requirements, context=context)
    if not review.check_blind_isolation(package):
        raise ValueError('blind input contains prior results')
    package['isolation'] = 'UNVERIFIED' if ob['mode'] == 'BLIND_REVIEW' else 'NOT_APPLICABLE'
    db.execute('INSERT OR REPLACE INTO gap_review_inputs VALUES (?,?,?)',
               (obligation_id, plan_id, json.dumps(package, ensure_ascii=False)))
    return package


def record_result(db, obligation, package, result, evidence_ids):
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


def transition(db, finding_id, state, actor, reason):
    if not actor or not reason:
        raise ValueError('actor and reason required')
    db.execute('BEGIN IMMEDIATE')
    try:
        row = db.execute('SELECT body FROM gap_review_findings WHERE id=?', (finding_id,)).fetchone()
        if not row:
            raise ValueError('finding unavailable')
        ledger = review.Ledger()
        ledger.findings[finding_id] = json.loads(row[0])
        ledger.move(finding_id, state, actor, reason)
        body = ledger.findings[finding_id]
        db.execute('UPDATE gap_review_findings SET body=? WHERE id=?', (json.dumps(body, ensure_ascii=False), finding_id))
        db.execute('INSERT INTO gap_review_history(finding_id,actor,reason,at,body) VALUES (?,?,?,?,?)',
                   (finding_id, actor, reason, time.time(), json.dumps(body, ensure_ascii=False)))
        db.commit()
        return body
    except BaseException:
        db.rollback()
        raise
