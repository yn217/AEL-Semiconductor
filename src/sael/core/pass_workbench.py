"""Scoped analysis-pass policy, blind handoff and execution provenance (SEC-016)."""
import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path

import analysis_pass as ap
import ai_task_planner as planner
from security_confidentiality import check_relative_path

BLIND_MODES = {'INDEPENDENT_EXTRACTION', 'PERSPECTIVE_EXTRACTION', 'NEGATIVE_REVIEW'}
BINDING = ('scopeId', 'snapshotId', 'profileId', 'generation', 'decompositionDigest')
PROMPT_REV = 'extract-v1'
PROMPT = ('原文と指定観点から要求候補を抽出してください。原文にない動作を補わず、'
          '各義務を構造化契約で返してください。根拠の引用と locatorRef を保持し、'
          '不明点は未確定として返してください。')


def validate_passes(passes, scope):
    actual = dict(scope, scopeId=scope.get('scopeId', scope.get('coverageScopeId')))
    for p in passes:
        if 'mode' not in p:
            continue  # Legacy plans are unclassified.
        if p['mode'] not in BLIND_MODES:
            raise ValueError('review and alternate segmentation require their own verified input scope')
        if not all(isinstance(p.get(k), str) and p[k] for k in
                   ('passId', 'role', 'modelProfileRef', 'promptRevision', 'segmentationRevision')):
            raise ValueError('pass metadata incomplete')
        binding = p.get('scopeBinding')
        if binding and any(binding.get(k) != actual.get(k) for k in BINDING):
            raise ValueError('pass scope binding changed')
        for k in ('perspectiveIds', 'occurrenceIds'):
            if k in p and (not isinstance(p[k], list) or not p[k] or
                           any(not isinstance(v, str) or not v for v in p[k])):
                raise ValueError('invalid pass target set')


def make_policy(meta, profiles, max_passes, perspectives=None):
    if len(profiles) < 2 or max_passes < 1:
        raise ValueError('two profile references and a positive pass limit required')
    proposal = ap.plan_passes(meta['planId'], spec_version=meta['decompositionDigest'],
        scope_digest=meta['fingerprint'], expected_set_ref=meta['fingerprint'], profiles=profiles,
        prompt_rev=PROMPT_REV, seg_rev=meta['decompositionDigest'], max_passes=max_passes + 1,
        high_risk_set_ref='PERSPECTIVE-TARGET' if perspectives else None)
    result, deferred = [], list(proposal['unresolvedPasses'])
    for p in proposal['passes']:
        if p.mode not in BLIND_MODES:
            deferred.append(p.passId)
            continue
        if len(result) >= max_passes:
            deferred.append(p.passId)
            continue
        row = dict(passId=p.passId, role=p.mode, mode=p.mode, modelProfileRef=p.modelProfileRef,
            promptRevision=p.promptRevision, segmentationRevision=p.segmentationRevision,
            expectedObligationSetRef=meta['fingerprint'], expectedObligationSetDigest=meta['obligationSetDigest'],
            scopeBinding={k: meta[k] for k in BINDING})
        if p.mode == 'PERSPECTIVE_EXTRACTION':
            row['perspectiveIds'] = list(perspectives)
        result.append(row)
    return dict(passes=result, deferredPasses=deferred, scopeBinding={k: meta[k] for k in BINDING},
                note='Comparison passes require prior results and remain separate from blind extraction.')


def recover_set_digest(db):
    h = hashlib.sha256()
    for row in db.execute('SELECT body FROM shards ORDER BY number'):
        grouped = {}
        for e in json.loads(row[0])['plan']['expected']:
            grouped.setdefault(e['occurrenceId'], []).append((e['perspectiveId'], e['revision']))
        for oid, refs in grouped.items():
            h.update((planner.canonical([oid, sorted(refs)]) + '\n').encode())
    return h.hexdigest()


def plan_path(root):
    pointer = check_relative_path(root, '.sael/coverage/active-plan.json')
    name = 'plans.sqlite3'
    if pointer.exists():
        data = json.loads(pointer.read_text(encoding='utf-8'))
        name = data['name']
        if not re.fullmatch(r'plans(?:-[A-Za-z0-9_-]+)?\.sqlite3', name):
            raise ValueError('invalid active plan pointer')
    rel = '.sael/coverage/' + name
    path = check_relative_path(root, rel)
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, rel + suffix)
    return path


def activate(root, name, expected):
    import planner_workbench as wb
    if not re.fullmatch(r'plans(?:-[A-Za-z0-9_-]+)?\.sqlite3', name):
        raise ValueError('invalid plan name')
    folder = check_relative_path(root, '.sael/coverage')
    lock = check_relative_path(root, '.sael/coverage/active-plan.lock')
    target = check_relative_path(root, '.sael/coverage/' + name)
    pointer = check_relative_path(root, '.sael/coverage/active-plan.json')
    tmp = check_relative_path(root, '.sael/coverage/active-plan.tmp')
    if not target.is_file():
        raise ValueError('plan missing')
    def meta(path):
        db = wb.readonly(path)
        try:
            row = db.execute('SELECT body FROM plan_meta WHERE id=1').fetchone()
            m = json.loads(row[0])
            count = db.execute('SELECT COUNT(*) FROM shards').fetchone()[0]
            if count != m['shardCount']:
                raise ValueError('plan is incomplete')
            return m
        finally:
            db.close()
    with open(lock, 'x', encoding='utf-8') as handle:
        handle.write(str(os.getpid()))
    try:
        old = plan_path(root)
        current = meta(old)['fingerprint'] if old.exists() else 'NONE'
        if current != expected:
            raise ValueError('active plan changed')
        new = meta(target)
        tmp.write_text(json.dumps(dict(name=name, fingerprint=new['fingerprint'])), encoding='utf-8')
        os.replace(tmp, pointer)
        return new['fingerprint']
    finally:
        lock.unlink()


def pass_info(shard, task):
    return next((p for p in shard['plan']['passes'] if p['passId'] == task['passId']), None)


def blind_package(root, snapshot, profile, task_id, shard):
    import run_workbench as rw
    task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    info = pass_info(shard, task)
    if not info or info.get('mode') not in BLIND_MODES:
        raise ValueError('explicit blind pass policy required')
    if info['promptRevision'] != PROMPT_REV:
        raise ValueError('unknown prompt revision')
    original = rw.package(root, snapshot, profile, task_id)
    items = []
    for e in original['primary']:
        src = e['source']
        items.append(dict(kind='source', obligationId=e['obligationId'], occurrenceId=e['occurrenceId'],
            perspectiveId=e['perspectiveId'], perspectiveRevision=e.get('perspectiveRevision', e.get('packRevision')),
            question=(e.get('question') or {}).get('question'),
            source={k: src.get(k) for k in ('text', 'digest', 'locatorRef', 'locator', 'version', 'documentId')}))
    for e in original['supplementary']:
        src = e.get('source') or {}
        items.append(dict(kind='related_source', occurrenceId=e['occurrenceId'],
            source={k: src.get(k) for k in ('text', 'digest', 'locatorRef', 'locator', 'version', 'documentId')}))
    items.extend([dict(kind='contract', header=original['contractHeader']),
                  dict(kind='budget', manifest=original['budget']),
                  dict(kind='perspective', instruction=PROMPT, revision=PROMPT_REV)])
    pack = ap.build_package(items)
    return dict(package=pack, passId=info['passId'], mode=info['mode'], modelProfileRef=info['modelProfileRef'],
                attempt=original['attempt'], generation=original['generation'],
                isolation=ap.independence_record(package_denied=True, session='UNKNOWN', model_relation='UNKNOWN',
                                                 enforced=False))


SCHEMA = """CREATE TABLE IF NOT EXISTS pass_attempts (
 attempt TEXT PRIMARY KEY, task TEXT NOT NULL, pass_id TEXT NOT NULL, package_digest TEXT NOT NULL,
 body TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS pass_events (seq INTEGER PRIMARY KEY AUTOINCREMENT, attempt TEXT NOT NULL,
 actor TEXT NOT NULL, reason TEXT NOT NULL, at REAL NOT NULL, body TEXT NOT NULL);"""


def action(root, snapshot, profile, task_id, shard, ledger, operation, actor, reason, payload):
    task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    info = pass_info(shard, task)
    if operation == 'pass-contaminate':
        if (not isinstance(payload, dict) or set(payload) != {'attempt', 'evidence'} or
                not isinstance(payload['evidence'], str) or not payload['evidence'].strip()):
            raise ValueError('contamination evidence required')
        ledger.db.executescript(SCHEMA)
        with ledger._tx():
            row = ledger.db.execute('SELECT body FROM pass_attempts WHERE attempt=? AND task=?',
                                    (payload['attempt'], task_id)).fetchone()
            if not row:
                raise ValueError('prepared attempt unavailable')
            body = json.loads(row[0])
            body['isolation'] = dict(body['isolation'], blindInput=False, isolationStatus='VIOLATED',
                                     priorResultsAccess='VIOLATED')
            body['violation'] = dict(actor=actor, reason=reason, evidence=payload['evidence'])
            ledger.db.execute('UPDATE pass_attempts SET body=? WHERE attempt=?',
                              (json.dumps(body, ensure_ascii=False), payload['attempt']))
            ledger.db.execute('INSERT INTO pass_events(attempt,actor,reason,at,body) VALUES(?,?,?,?,?)',
                (payload['attempt'], actor, reason, time.time(), json.dumps(body['violation'], ensure_ascii=False)))
        return body
    if operation == 'pass-overview':
        rows = []
        quarantined = set()
        have = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='pass_attempts'").fetchone()
        if have:
            quarantined = {r[0] for r in ledger.db.execute('SELECT attempt,body FROM pass_attempts')
                           if not json.loads(r[1])['isolation']['blindInput']}
        prepared_attempts = {r[0] for r in ledger.db.execute('SELECT attempt FROM pass_attempts')} if have else set()
        for p in shard['plan']['passes']:
            tasks = [t for t in shard['plan']['tasks'] if t['passId'] == p['passId'] and t['status'] != 'SUPERSEDED']
            ids = [t['taskId'] for t in tasks]
            expected = sum(len(t['primary']) for t in tasks)
            done = sum(ledger.db.execute('SELECT COUNT(*) FROM results WHERE task_id=?', (tid,)).fetchone()[0] for tid in ids)
            usable = sum(r[0] in prepared_attempts and r[0] not in quarantined for tid in ids for r in ledger.db.execute(
                'SELECT attempt_id FROM results WHERE task_id=?', (tid,)))
            prepared = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='pass_attempts'").fetchone()
            bindings = []
            if prepared:
                for tid in ids:
                    bindings.extend(json.loads(r[0]) for r in ledger.db.execute(
                        'SELECT body FROM pass_attempts WHERE task=?', (tid,)))
            blind = bool(bindings) and all(b['isolation']['blindInput'] for b in bindings)
            rows.append(dict(passId=p['passId'], mode=p.get('mode', 'UNCLASSIFIED'),
                modelProfileRef=p.get('modelProfileRef', 'UNKNOWN'), expected=expected, accepted=done,
                remaining=expected-done, structuralAccepted=done, nonQuarantinedAccepted=usable,
                state='COMPLETED' if expected and done == expected else 'PLANNED',
                preparedAttempts=len(bindings), blindPackageRecorded=blind,
                quarantinedAttempts=sum(not b['isolation']['blindInput'] for b in bindings),
                comparisonReady=bool(expected and done == expected and usable == done),
                environmentIsolation='UNVERIFIED', cognitiveIndependence='UNKNOWN'))
        return dict(passes=rows, note='Model diversity and external session isolation are not verified.')
    if operation == 'pass-matrix':
        import run_workbench as rw
        payload = payload or {}
        offset, limit = payload.get('offset', 0), payload.get('limit', 100)
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError('invalid matrix page')
        have = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='pass_attempts'").fetchone()
        quarantined = {r[0] for r in ledger.db.execute('SELECT attempt,body FROM pass_attempts')
                       if not json.loads(r[1])['isolation']['blindInput']} if have else set()
        accepted = {(r[0], r[1]): 'QUARANTINED' if r[2] in quarantined else 'ACCEPTED'
                    for r in ledger.db.execute('SELECT task_id,key,attempt_id FROM results')}
        assigned = {}
        for t in shard['plan']['tasks']:
            if t['status'] == 'SUPERSEDED':
                continue
            for e in t['primary']:
                assigned[(t['passId'], e['occurrenceId'], e['perspectiveId'])] = (t, rw.key(e))
        expected = shard['plan']['expected']
        rows = []
        for e in expected[offset:offset + limit]:
            cells = {}
            for p in shard['plan']['passes']:
                found = assigned.get((p['passId'], e['occurrenceId'], e['perspectiveId']))
                if not found:
                    cells[p['passId']] = dict(state='PREEXISTING' if e.get('state') == 'valid' else 'NOT_TARGETED')
                else:
                    t, key = found
                    state = accepted.get((t['taskId'], key), t['status'] if t['status'] == 'BLOCKED' else 'PENDING')
                    cells[p['passId']] = dict(state=state, taskId=t['taskId'])
            rows.append(dict(occurrenceId=e['occurrenceId'], perspectiveId=e['perspectiveId'],
                             revision=e['revision'], passes=cells))
        return dict(rows=rows, total=len(expected), offset=offset, limit=limit)
    pack = blind_package(root, snapshot, profile, task_id, shard)
    if operation == 'pass-package':
        return pack
    if operation != 'pass-prepare':
        raise ValueError('unknown pass action')
    if not pack['attempt'] or not pack['generation']:
        raise ValueError('claim task before preparing a pass')
    if not isinstance(payload, dict) or set(payload) - {'packageDigest', 'sessionRef'} or \
            payload['packageDigest'] != pack['package']['digest']:
        raise ValueError('blind package digest required')
    session_ref = payload.get('sessionRef')
    if session_ref is not None and (not isinstance(session_ref, str) or not session_ref.strip()):
        raise ValueError('invalid session reference')
    session_digest = planner.digest(session_ref) if session_ref else None
    isolation = dict(pack['isolation'])
    if session_digest:
        isolation['sessionIsolation'] = 'DECLARED'
    ledger._require_current(pack['attempt'], pack['generation'])
    body = dict(passId=info['passId'], taskId=task_id, attempt=pack['attempt'],
        packageDigest=pack['package']['digest'], modelProfileRef=info['modelProfileRef'],
        promptRevision=info['promptRevision'], segmentationRevision=info['segmentationRevision'],
        isolation=isolation, sessionRefDigest=session_digest, preparedBy=actor, reason=reason)
    ledger.db.executescript(SCHEMA)
    with ledger._tx():
        ledger._require_current(pack['attempt'], pack['generation'])
        old = ledger.db.execute('SELECT package_digest,body FROM pass_attempts WHERE attempt=?', (pack['attempt'],)).fetchone()
        if old and old[0] != body['packageDigest']:
            raise ValueError('attempt already bound to another package')
        if old:
            prior = json.loads(old['body'])
            if prior.get('sessionRefDigest') != session_digest:
                raise ValueError('attempt session declaration already recorded')
            return prior
        if session_digest:
            for row in ledger.db.execute('SELECT body FROM pass_attempts WHERE pass_id!=?', (info['passId'],)):
                if json.loads(row[0]).get('sessionRefDigest') == session_digest:
                    raise ValueError('session reference reused across passes in this shard')
        ledger.db.execute('INSERT OR IGNORE INTO pass_attempts VALUES(?,?,?,?,?)',
            (pack['attempt'], task_id, info['passId'], body['packageDigest'], json.dumps(body, ensure_ascii=False)))
    return body


def require_prepared(ledger, shard, task, attempt):
    info = pass_info(shard, task)
    if not info or info.get('mode') not in BLIND_MODES:
        return
    have = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='pass_attempts'").fetchone()
    row = ledger.db.execute('SELECT task,pass_id,body FROM pass_attempts WHERE attempt=?', (attempt,)).fetchone() if have else None
    if not row or row['task'] != task['taskId'] or row['pass_id'] != task['passId'] or \
            not json.loads(row['body'])['isolation']['blindInput']:
        raise ValueError('prepare the blind pass package before registering output')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    plan = sub.add_parser('policy')
    plan.add_argument('--plan-db', required=True, type=Path)
    plan.add_argument('--profiles', nargs='+', required=True)
    plan.add_argument('--max-passes', type=int, default=2)
    plan.add_argument('--perspectives', nargs='+')
    plan.add_argument('--output', required=True, type=Path)
    act = sub.add_parser('activate')
    act.add_argument('--root', required=True, type=Path)
    act.add_argument('--name', required=True)
    act.add_argument('--expected-active', required=True)
    args = p.parse_args()
    if args.command == 'policy':
        import planner_workbench as wb
        db = wb.readonly(args.plan_db)
        try:
            meta = json.loads(db.execute('SELECT body FROM plan_meta WHERE id=1').fetchone()[0])
            if 'obligationSetDigest' not in meta:
                meta['obligationSetDigest'] = recover_set_digest(db)
        finally:
            db.close()
        policy = make_policy(meta, args.profiles, args.max_passes, args.perspectives)
        # Planner accepts the passes array directly.
        args.output.write_text(json.dumps(policy['passes'], ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(dict(deferredPasses=policy['deferredPasses'], output=str(args.output)), ensure_ascii=False))
    else:
        print(activate(args.root, args.name, args.expected_active))


if __name__ == '__main__':
    main()
