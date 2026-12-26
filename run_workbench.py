"""Local, shard-scoped execution bridge for source-bound AI plans (SEC-011)."""
import json
import time
from pathlib import Path

import ai_task_planner as planner
import planner_workbench as workbench
from run_ledger import RunLedger, LedgerError, digest_of
from security_confidentiality import check_relative_path


def key(entry):
    return planner.canonical([entry['occurrenceId'], entry['perspectiveId'],
                              entry.get('perspectiveRevision', entry.get('packRevision'))])


def load(root, snapshot, profile, task_id):
    view = workbench.workbench_page(root, snapshot, profile, limit=1)
    if not view.get('available') or view['stale']:
        raise ValueError('plan unavailable or stale')
    path = check_relative_path(root, '.sael/coverage/plans.sqlite3')
    db = workbench.readonly(path)
    try:
        row = db.execute('SELECT shard FROM tasks WHERE id=?', (task_id,)).fetchone()
        dg, body = db.execute('SELECT digest,body FROM shards WHERE number=?', row).fetchone()
        shard = json.loads(body)
        if planner.digest(shard) != dg:
            raise ValueError('shard digest mismatch')
    finally:
        db.close()
    return dg, shard


def open_shard(root, dg, shard, create=False):
    name = '.sael/coverage/runs/' + dg + '.sqlite3'
    path = check_relative_path(root, name)
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, name + suffix)
    if not create and not path.exists():
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    ledger = RunLedger(path)
    plan = shard['plan']
    pid = plan['planId'] + '-' + dg
    try:
        row = ledger.db.execute('SELECT digest FROM plans WHERE plan_id=?', (pid,)).fetchone()
        if row is None and create:
            specs = {}
            for task in plan['tasks']:
                if task['status'] == 'SUPERSEDED':
                    continue
                manifest = dict(taskId=task['taskId'], inputDigest=task['inputDigest'],
                    primary=task['primary'], supplementary=task['supplementary'],
                    budgetManifest=task.get('budgetManifest'), shardDigest=dg, passId=task['passId'])
                specs[task['taskId']] = dict(scope_digest=plan['scopeDigest'],
                    obligations=[key(e) for e in task['primary']], input_manifest=manifest,
                    source_version=plan['snapshotId'], viewpoint_version=plan['profileId'],
                    contract_version=planner.RESULT_CONTRACT_VERSION,
                    depends_on=task['dependencies'],
                    blocked_reason=(task.get('blockReason') or 'PLANNER_BLOCKED') if task['status'] != 'PLANNED' else None)
            if specs:
                try:
                    ledger.create_plan(pid, dg, specs, dict(project=plan['projectId'],
                        snapshot=plan['snapshotId'], profile=plan['profileId'], budget_policy=shard.get('budgetConfig', {})))
                except Exception:
                    # Another initializer may have committed the same immutable shard.
                    if ledger.db.execute('SELECT digest FROM plans WHERE plan_id=?', (pid,)).fetchone() is None:
                        raise
            else:
                raise ValueError('no executable tasks')
        elif row is None or row[0] != dg:
            raise ValueError('ledger binding mismatch')
        return ledger
    except Exception:
        ledger.close()
        raise


def page(root, snapshot, profile, task_id):
    dg, shard = load(root, snapshot, profile, task_id)
    task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    ledger = open_shard(root, dg, shard)
    if not ledger:
        return dict(initialized=False, plannerStatus=task['status'], shardDigest=dg)
    try:
        row = ledger.db.execute('SELECT * FROM tasks WHERE task_id=?', (task_id,)).fetchone()
        if row is None:
            return dict(initialized=True, plannerStatus=task['status'], state='SUPERSEDED', shardDigest=dg)
        def rows(sql):
            return [dict(r) for r in ledger.db.execute(sql, (task_id,))]
        return dict(initialized=True, state=row['state'], plannerStatus=task['status'], shardDigest=dg,
            attempt=row['attempt_id'], generation=row['lease_gen'], worker=row['worker'], expires=row['expires'],
            remaining=ledger.remaining(task_id), committed=rows('SELECT key,digest FROM results WHERE task_id=?'),
            shardStates={r[0]: r[1] for r in ledger.db.execute('SELECT state,COUNT(*) FROM tasks GROUP BY state')},
            staged=rows('SELECT s.attempt_id,s.key,s.digest FROM staging s JOIN attempts a USING(attempt_id) WHERE a.task_id=?'),
            dependencies=rows('SELECT depends_on FROM task_deps WHERE task_id=?'),
            attempts=rows('SELECT * FROM attempts WHERE task_id=?'),
            checkpoints=rows('SELECT * FROM checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 20'),
            events=rows('SELECT * FROM events WHERE task_id=? ORDER BY seq DESC LIMIT 30'),
            conflicts=rows('SELECT * FROM conflicts WHERE task_id=?'))
    finally:
        ledger.close()


def action(root, snapshot, profile, task_id, operation, actor, reason, expected_digest, payload=None):
    dg, shard = load(root, snapshot, profile, task_id)
    if dg != expected_digest or not actor or not reason:
        raise ValueError('current shard digest, actor and reason required')
    task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    if task['status'] != 'PLANNED':
        raise ValueError('planner task is blocked or superseded')
    ledger = open_shard(root, dg, shard, create=operation == 'initialize')
    if ledger is None:
        raise ValueError('initialize ledger first')
    now = time.time()
    try:
        if operation == 'initialize':
            pass
        elif operation == 'claim':
            lease = ledger.lease(actor, now, 3600, task_id=task_id)
            if not lease:
                raise ValueError('task not ready or dependencies incomplete')
            _, att, gen = lease
            ledger.start(att, gen)
        elif operation == 'pause':
            ledger.request_pause(task_id, now)
        elif operation == 'resume':
            ledger.requeue(task_id, now, 'MANUAL_RESUME')
        elif operation == 'recover':
            expected = {t['taskId']: [key(e) for e in t['primary']] for t in shard['plan']['tasks']
                        if t['status'] != 'SUPERSEDED'}
            versions = {tid: dict(source_version=snapshot, viewpoint_version=profile,
                        contract_version=planner.RESULT_CONTRACT_VERSION) for tid in expected}
            pid = shard['plan']['planId'] + '-' + dg
            report = ledger.recover(now, expected, plan_digests={pid: dg}, current_versions=versions)
            return dict(recovery=report)
        elif operation == 'submit':
            if not isinstance(payload, dict) or set(payload) != {'attempt', 'generation', 'inputDigest', 'results'}:
                raise ValueError('invalid result envelope')
            if payload['inputDigest'] != task['inputDigest'] or not isinstance(payload['results'], dict):
                raise ValueError('input digest mismatch')
            allowed = {key(e): e['occurrenceId'] for e in task['primary']}
            results = {}
            for k, value in payload['results'].items():
                if k not in allowed or not isinstance(value, dict) or value.get('obligationId') != k or value.get('inputDigest') != task['inputDigest']:
                    raise ValueError('invalid obligation or input binding')
                evidence = value.get('evidence')
                oid = allowed[k]
                source_digest = shard['occurrenceRefs'][oid]['digest']
                if not isinstance(evidence, list) or not any(isinstance(e, dict) and e.get('occurrenceId') == oid
                    and e.get('digest') == source_digest for e in evidence):
                    raise ValueError('source evidence mismatch')
                results[k] = planner.canonical(value)
            att, gen = payload['attempt'], payload['generation']
            owner = ledger.db.execute('SELECT task_id,state,generation FROM attempts WHERE attempt_id=?', (att,)).fetchone()
            if not owner or owner['task_id'] != task_id or owner['generation'] != gen:
                raise ValueError('attempt mismatch')
            if owner['state'] == 'COMMITTED':
                for k, v in results.items():
                    old = ledger.db.execute('SELECT digest FROM results WHERE task_id=? AND key=? AND attempt_id=?',
                                            (task_id, k, att)).fetchone()
                    if not old or old[0] != digest_of(v):
                        raise ValueError('conflicting replay')
                return dict(replayed=True, count=len(results))
            ledger._require_current(att, gen)
            expiry = ledger.db.execute('SELECT expires FROM tasks WHERE task_id=?', (task_id,)).fetchone()[0]
            if expiry is None or expiry <= now:
                raise ValueError('lease expired; recover before resuming')
            ledger.stage_result(att, results)
            inp = ledger.db.execute('SELECT input_digest FROM task_inputs WHERE task_id=?', (task_id,)).fetchone()[0]
            summary = ledger.commit_result(att, gen, now, manifest_digest=inp,
                versions=dict(source_version=snapshot, viewpoint_version=profile,
                              contract_version=planner.RESULT_CONTRACT_VERSION),
                schema=dict(required=['obligationId', 'inputDigest', 'evidence']), require_evidence=True)
            return dict(summary=summary)
        else:
            raise ValueError('unknown operation')
    finally:
        ledger.close()
    return page(root, snapshot, profile, task_id)


def package(root, snapshot, profile, task_id):
    dg, shard = load(root, snapshot, profile, task_id)
    t = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    state = page(root, snapshot, profile, task_id)
    remaining = set(state.get('remaining', [key(e) for e in t['primary']]))
    identity_path = check_relative_path(root, '.sael/coverage/identity.sqlite3')
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, '.sael/coverage/identity.sqlite3' + suffix)
    identity = workbench.readonly(identity_path)
    try:
        def source(oid):
            ref = dict(shard['occurrenceRefs'].get(oid) or {})
            row = identity.execute('SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?',
                                   (oid, ref.get('digest'))).fetchone()
            if row:
                ref['text'] = row[0]
            elif ref:
                raise ValueError('source content unavailable or changed')
            return ref
        sources = {e['occurrenceId']: source(e['occurrenceId']) for e in t['primary'] + t['supplementary']}
    finally:
        identity.close()
    primary = [dict(e, obligationId=key(e), source=sources[e['occurrenceId']],
                    question=shard['obligationRefs'].get(planner.canonical([e['occurrenceId'], e['perspectiveId'],
                        e.get('perspectiveRevision', e.get('packRevision'))])))
               for e in t['primary'] if key(e) in remaining]
    pkg = dict(taskId=task_id, inputDigest=t['inputDigest'], shardDigest=dg, passId=t['passId'],
               primary=primary, supplementary=[dict(e, source=sources[e['occurrenceId']])
                    for e in t['supplementary']], budget=t.get('budgetManifest'),
               resultContract=planner.RESULT_CONTRACT_VERSION, attempt=state.get('attempt'),
               generation=state.get('generation'))
    pkg['packageDigest'] = planner.digest(pkg)
    return pkg
