"""Local, shard-scoped execution bridge for source-bound AI plans (SEC-011)."""
import json
import re
import sqlite3
import time
from collections import OrderedDict
from pathlib import Path
from threading import Lock

import ai_task_planner as planner
import planner_workbench as workbench
from run_ledger import RunLedger, LedgerError, digest_of
from security_confidentiality import check_relative_path


# Shards are immutable by digest. Reuse parsed, verified data across queue
# refreshes, while checking the stored body on every read. Keep the cache
# bounded and never use it to bypass snapshot or permission checks.
_shards = OrderedDict()
_shard_lock = Lock()
_shard_chars = 0
_shard_limit = 32 * 1024 * 1024


def verified_shard(digest, body):
    global _shard_chars
    with _shard_lock:
        cached = _shards.get(digest)
        if cached is not None and cached[0] == body:
            _shards.move_to_end(digest)
            return cached[1]
    shard = json.loads(body)
    if planner.digest(shard) != digest:
        raise ValueError('shard digest mismatch')
    if len(body) <= _shard_limit:
        with _shard_lock:
            old = _shards.pop(digest, None)
            if old:
                _shard_chars -= len(old[0])
            _shards[digest] = (body, shard)
            _shard_chars += len(body)
            while len(_shards) > 4 or _shard_chars > _shard_limit:
                _, (previous, _) = _shards.popitem(last=False)
                _shard_chars -= len(previous)
    return shard


def key(entry):
    return planner.canonical([entry['occurrenceId'], entry['perspectiveId'],
                              entry.get('perspectiveRevision', entry.get('packRevision'))])


def load(root, snapshot, profile, task_id):
    view = workbench.workbench_page(root, snapshot, profile, limit=1)
    if not view.get('available') or view['stale']:
        raise ValueError('plan unavailable or stale')
    from pass_workbench import plan_path
    path = plan_path(root)
    db = workbench.readonly(path)
    try:
        row = db.execute('SELECT shard FROM tasks WHERE id=?', (task_id,)).fetchone()
        dg, body = db.execute('SELECT digest,body FROM shards WHERE number=?', row).fetchone()
        shard = verified_shard(dg, body)
    finally:
        db.close()
    return dg, shard


def open_shard(root, dg, shard, create=False, *, readonly=False):
    if create and readonly:
        raise ValueError('cannot initialize a read-only ledger')
    name = '.sael/coverage/runs/' + dg + '.sqlite3'
    path = check_relative_path(root, name)
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, name + suffix)
    if not create and not path.exists():
        return None
    if readonly:
        ledger = RunLedger.open_readonly(path)
    else:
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


def detail_rows(ledger, task_id, section, offset=0, limit=100):
    """Page large task evidence without loading all obligations into the viewer."""
    queries = {
        'remaining': ('SELECT o.key FROM obligations o WHERE o.task_id=? AND NOT EXISTS '
                      '(SELECT 1 FROM results r WHERE r.task_id=o.task_id AND r.key=o.key)', 'o.key'),
        'committed': ('SELECT key,digest,attempt_id FROM results WHERE task_id=?', 'key'),
        'staged': ('SELECT s.attempt_id,s.key,s.digest FROM staging s JOIN attempts a USING(attempt_id) '
                   'WHERE a.task_id=?', 's.attempt_id,s.key'),
        'attempts': ('SELECT * FROM attempts WHERE task_id=?', 'generation DESC,attempt_id'),
        'dependencies': ('SELECT depends_on FROM task_deps WHERE task_id=?', 'depends_on'),
        'conflicts': ('SELECT * FROM conflicts WHERE task_id=?', 'id DESC'),
        # Event details can contain provider output or sensitive diagnostics.
        'events': ('SELECT seq,ts,kind FROM events WHERE task_id=?', 'seq DESC'),
    }
    if section not in queries or type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError('invalid task detail page')
    sql, order = queries[section]
    total = ledger.db.execute('SELECT COUNT(*) FROM (' + sql + ')', (task_id,)).fetchone()[0]
    rows = ledger.db.execute(sql + ' ORDER BY ' + order + ' LIMIT ? OFFSET ?', (task_id, limit, offset))
    items = [r['key'] if section == 'remaining' else dict(r) for r in rows]
    return dict(items=items, total=total, offset=offset, nextOffset=offset+limit if offset+limit < total else None)


def event_cursor_page(ledger, task_id, before=None, limit=100):
    """Read newest-first events using the indexed sequence, without a count or offset scan."""
    if type(limit) is not int or not 1 <= limit <= 200 or (before is not None and
            (type(before) is not int or before < 1 or before > 9223372036854775807)):
        raise ValueError('invalid event cursor')
    if before is None:
        rows = ledger.db.execute('SELECT seq,ts,kind FROM events WHERE task_id=? ORDER BY seq DESC LIMIT ?',
                                 (task_id, limit + 1)).fetchall()
    else:
        rows = ledger.db.execute('SELECT seq,ts,kind FROM events WHERE task_id=? AND seq<? ORDER BY seq DESC LIMIT ?',
                                 (task_id, before, limit + 1)).fetchall()
    return dict(items=[dict(r) for r in rows[:limit]], nextBefore=rows[limit - 1]['seq'] if len(rows) > limit else None)


def detail_page(root, snapshot, profile, task_id, section, offset=0, limit=100, *, cursor=False, before=None):
    if (cursor and (section != 'events' or offset != 0)) or (before is not None and not cursor):
        raise ValueError('invalid cursor request')
    dg, shard = load(root, snapshot, profile, task_id)
    if section == 'subscription':
        from sael.ai.subscription_execution_journal import SubscriptionJournal
        task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
        work_digest = planner.digest(dict(taskId=task_id, inputDigest=task['inputDigest'],
            shardDigest=dg, passId=task['passId'], scopeDigest=shard['plan']['scopeDigest']))
        name = '.sael/verification/subscription-execution.sqlite3'
        path = check_relative_path(root, name)
        for suffix in ('-wal', '-shm', '-journal'):
            check_relative_path(root, name + suffix)
        return SubscriptionJournal.work_history_page(path, work_digest, offset, limit)
    ledger = open_shard(root, dg, shard, readonly=True)
    if ledger is None:
        raise ValueError('ledger not initialized')
    try:
        if cursor:
            if section != 'events' or offset != 0:
                raise ValueError('invalid cursor request')
            return event_cursor_page(ledger, task_id, before, limit)
        if before is not None:
            raise ValueError('cursor required')
        return detail_rows(ledger, task_id, section, offset, limit)
    finally:
        ledger.close()


def page(root, snapshot, profile, task_id):
    dg, shard = load(root, snapshot, profile, task_id)
    task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    ledger = open_shard(root, dg, shard, readonly=True)
    if not ledger:
        return dict(initialized=False, plannerStatus=task['status'], shardDigest=dg)
    try:
        row = ledger.db.execute('SELECT * FROM tasks WHERE task_id=?', (task_id,)).fetchone()
        if row is None:
            return dict(initialized=True, plannerStatus=task['status'], state='SUPERSEDED', shardDigest=dg)
        priority_row = ledger.db.execute('SELECT priority FROM task_priorities WHERE task_id=?', (task_id,)).fetchone()
        plan_state = ledger.db.execute('SELECT state FROM plans WHERE plan_id=?',
                                      (shard['plan']['planId'] + '-' + dg,)).fetchone()[0]
        def rows(sql):
            return [dict(r) for r in ledger.db.execute(sql, (task_id,))]
        has_output = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='output_diagnostics'").fetchone()
        has_contract = ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='structured_checks'").fetchone()
        checks = []
        from sael.ai.subscription_execution_journal import SubscriptionJournal
        journal_name = '.sael/verification/subscription-execution.sqlite3'
        journal_path = check_relative_path(root, journal_name)
        for suffix in ('-wal', '-shm'):
            check_relative_path(root, journal_name + suffix)
        work_digest = planner.digest(dict(taskId=task_id, inputDigest=task['inputDigest'],
            shardDigest=dg, passId=task['passId'], scopeDigest=shard['plan']['scopeDigest']))
        try:
            subscription_history = SubscriptionJournal.work_history(journal_path, work_digest)
            subscription_holds = SubscriptionJournal.work_holds(journal_path, work_digest)
        except (sqlite3.Error, ValueError, KeyError):
            subscription_history = None
            subscription_holds = None
        if has_contract:
            for c in ledger.db.execute('SELECT s.attempt,s.result FROM structured_checks s JOIN attempts a '
                                      'ON a.attempt_id=s.attempt WHERE a.task_id=? ORDER BY a.generation DESC LIMIT 20',
                                      (task_id,)):
                r = json.loads(c['result'])
                checks.append(dict(attempt=c['attempt'], **{k: r[k] for k in
                    ('counts', 'quarantined', 'diagnostics', 'missing', 'semanticReview', 'adapterLog')}))
        details = {section: detail_rows(ledger, task_id, section) for section in
                   ('remaining', 'committed', 'staged', 'attempts', 'dependencies', 'conflicts')}
        completion = ledger.plan_completion_preview(shard['plan']['planId'] + '-' + dg, limit=1)
        completion.pop('missing')
        return dict(initialized=True, state=row['state'], priority=priority_row[0] if priority_row else 0, planState=plan_state,
            completionPreview=completion,
            activeAttemptCount=ledger.db.execute("SELECT COUNT(*) FROM attempts WHERE task_id=? "
                "AND state IN ('CREATED','RUNNING','RESULT_STAGED')", (task_id,)).fetchone()[0],
            subscriptionHistory=subscription_history,
            subscriptionHolds=subscription_holds,
            plannerStatus=task['status'], shardDigest=dg,
            attempt=row['attempt_id'], generation=row['lease_gen'], worker=row['worker'], expires=row['expires'],
            remaining=details['remaining']['items'], committed=details['committed']['items'],
            detailPages={section: {k: v for k, v in result.items() if k != 'items'} for section, result in details.items()},
            shardStates={r[0]: r[1] for r in ledger.db.execute('SELECT state,COUNT(*) FROM tasks GROUP BY state')},
            staged=details['staged']['items'],
            diagnostics=rows('SELECT * FROM output_diagnostics WHERE task_id=? ORDER BY attempt_id,diagnostic_id') if has_output else [],
            structuredChecks=checks,
            dependencies=details['dependencies']['items'],
            attempts=details['attempts']['items'],
            checkpoints=rows('SELECT * FROM checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 20'),
            events=rows('SELECT * FROM events WHERE task_id=? ORDER BY seq DESC LIMIT 30'),
            conflicts=details['conflicts']['items'])
    finally:
        ledger.close()



def lease_observation(state, expires, now):
    """Describe the recorded lease at read time without asserting worker liveness."""
    if state not in ('LEASED', 'RUNNING', 'PAUSE_REQUESTED'):
        return 'NOT_APPLICABLE'
    if expires is None:
        return 'UNKNOWN'
    return 'EXPIRED' if expires < now else 'WITHIN_DEADLINE'

def queue_page(root, snapshot, profile, task_id, offset=0, limit=50, state=None, locate=False):
    """Read the execution queue for the selected task's immutable shard."""
    from sael.verification.run_ledger import TASK_TRANSITIONS
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError('invalid queue page')
    if state is not None and state not in TASK_TRANSITIONS:
        raise ValueError('invalid queue state')
    dg, shard = load(root, snapshot, profile, task_id)
    ledger = open_shard(root, dg, shard, readonly=True)
    if ledger is None:
        return dict(initialized=False, items=[], total=0, nextOffset=None)
    try:
        db = ledger.db
        counts = {r[0]: r[1] for r in db.execute('SELECT state,COUNT(*) FROM tasks GROUP BY state')}
        where, args = ('WHERE t.state=?', (state,)) if state else ('', ())
        total = counts.get(state, 0) if state else sum(counts.values())
        location = None
        if locate:
            selected = db.execute('''SELECT t.state,COALESCE(p.priority,0) FROM tasks t
                LEFT JOIN task_priorities p ON p.task_id=t.task_id WHERE t.task_id=?''', (task_id,)).fetchone()
            if selected is None or state and selected[0] != state:
                raise ValueError('selected task is outside the queue filter')
            prior = db.execute('''SELECT COUNT(*) FROM tasks t LEFT JOIN task_priorities p ON p.task_id=t.task_id
                WHERE (COALESCE(p.priority,0)<? OR (COALESCE(p.priority,0)=? AND t.task_id<?))'''
                + (' AND t.state=?' if state else ''),
                (selected[1], selected[1], task_id, *((state,) if state else ()))).fetchone()[0]
            offset = (prior // limit) * limit
            neighbors = db.execute('''SELECT t.task_id FROM tasks t LEFT JOIN task_priorities p ON p.task_id=t.task_id '''
                + ('WHERE t.state=? ' if state else '') +
                '''ORDER BY COALESCE(p.priority,0),t.task_id LIMIT 3 OFFSET ?''',
                (*((state,) if state else ()), max(0, prior - 1))).fetchall()
            center = 1 if prior else 0
            location = dict(position=prior + 1, previous=neighbors[0][0] if prior else None,
                            next=neighbors[center + 1][0] if center + 1 < len(neighbors) else None)
        rows = db.execute('''SELECT t.task_id,t.state,t.lease_gen,t.attempt_id,t.expires,t.reason,t.retry_not_before,
            COALESCE(p.priority,0) AS priority,
            (SELECT COUNT(*) FROM attempts a WHERE a.task_id=t.task_id) AS attempts
            FROM tasks t LEFT JOIN task_priorities p ON p.task_id=t.task_id ''' + where +
            ' ORDER BY COALESCE(p.priority,0),t.task_id LIMIT ? OFFSET ?', (*args, limit, offset))
        items = [dict(r, blockers=[], blockerCount=0) for r in rows]
        observed_at = time.time()
        for item in items:
            item['leaseObservation'] = lease_observation(item['state'], item['expires'], observed_at)

        if items:
            by_id = {item['task_id']: item for item in items}
            marks = ','.join('?' for _ in items)
            deps = db.execute('''SELECT * FROM (
                SELECT d.task_id,d.depends_on,t.state,
                COUNT(*) OVER (PARTITION BY d.task_id) AS total,
                ROW_NUMBER() OVER (PARTITION BY d.task_id ORDER BY d.depends_on) AS position
                FROM task_deps d LEFT JOIN tasks t ON t.task_id=d.depends_on
                WHERE d.task_id IN (''' + marks + ''') AND (t.state IS NULL OR t.state!='COMPLETE')
                ) WHERE position<=5 ORDER BY task_id,position''', tuple(by_id))
            for dep in deps:
                item = by_id[dep['task_id']]
                item['blockerCount'] = dep['total']
                item['blockers'].append(dict(taskId=dep['depends_on'], state=dep['state']))
        # Count task/pass assignments, retaining the task key so independent
        # passes never collapse into one obligation. Approval is a separate axis.
        expected, committed = ledger.queue_totals()
        metrics = dict(unit='TASK_OBLIGATION_ASSIGNMENT', expected=expected, committed=committed,
                       remaining=expected-committed, approved=None)
        return dict(initialized=True, items=items, counts=counts, total=total, offset=offset, location=location,
                    metrics=metrics, observedAt=observed_at, nextOffset=offset+limit if offset+limit < total else None, shardDigest=dg)
    finally:
        ledger.close()


def action(root, snapshot, profile, task_id, operation, actor, reason, expected_digest, payload=None, _checked=False):
    dg, shard = load(root, snapshot, profile, task_id)
    if dg != expected_digest or not actor or not reason:
        raise ValueError('current shard digest, actor and reason required')
    task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    if task['status'] != 'PLANNED':
        raise ValueError('planner task is blocked or superseded')
    if operation in ('plan-close-preview', 'plan-close'):
        from sael.review.task_result_review import closure
        if operation == 'plan-close' and (not isinstance(payload, dict) or set(payload) != {'preview'}):
            raise ValueError('closure preview required')
        if operation == 'plan-close-preview' and payload not in (None, {}):
            raise ValueError('invalid closure preview')
        ledger = open_shard(root, dg, shard)
        if ledger is None:
            raise ValueError('ledger not initialized')
        try:
            return closure(root, ledger, shard['plan']['planId'] + '-' + dg, actor=actor, reason=reason,
                           preview=(payload or {}).get('preview'), commit=operation == 'plan-close')
        finally:
            ledger.close()
    if operation in ('result-review-inspect', 'result-review-preview', 'result-review-commit'):
        from sael.review import task_result_review as result_review
        if not isinstance(payload, dict) or not isinstance(payload.get('key'), str):
            raise ValueError('result key required')
        ledger = open_shard(root, dg, shard, readonly=operation == 'result-review-inspect')
        if ledger is None:
            raise ValueError('ledger not initialized')
        try:
            if operation == 'result-review-inspect':
                if set(payload) != {'key'}:
                    raise ValueError('invalid review request')
                return result_review.inspect(root, ledger, task_id, payload['key'])
            required = {'key', 'decision', 'version', 'requestKey'}
            if operation == 'result-review-commit':
                required.add('preview')
            if set(payload) != required:
                raise ValueError('invalid review request')
            return result_review.decide(root, ledger, task_id, payload['key'], actor=actor,
                decision=payload['decision'], reason=reason, version=payload['version'],
                request_key=payload['requestKey'], preview=payload.get('preview'),
                commit=operation == 'result-review-commit')
        finally:
            ledger.close()
    if operation == 'plan-completion-preview':
        payload = payload or {}
        if not isinstance(payload, dict) or set(payload) - {'offset', 'limit'}:
            raise ValueError('invalid completion page')
        ledger = open_shard(root, dg, shard, readonly=True)
        if ledger is None:
            raise ValueError('ledger not initialized')
        try:
            from sael.review.task_result_review import approval_summary
            pid = shard['plan']['planId'] + '-' + dg
            result = ledger.plan_completion_preview(pid, payload.get('offset', 0), payload.get('limit', 50))
            approval = approval_summary(root, ledger, pid)
            if approval is not None:
                result.update(approved=approval['approved'], excluded=approval['excluded'])
                result['canClose'] = result['readyForReview'] and result['approved'] == result['expected']
                result['closureBlocker'] = None if result['canClose'] else 'APPROVAL_OR_PROCESSING_PENDING'
            return result
        finally:
            ledger.close()
    if operation == 'subscription-release':
        if (not isinstance(payload, dict) or set(payload) != {'token'}
                or not isinstance(payload['token'], str) or not payload['token']):
            raise ValueError('hold token required')
        from sael.ai.subscription_execution_journal import SubscriptionJournal
        path = check_relative_path(root, '.sael/verification/subscription-execution.sqlite3')
        work_digest = planner.digest(dict(taskId=task_id, inputDigest=task['inputDigest'],
            shardDigest=dg, passId=task['passId'], scopeDigest=shard['plan']['scopeDigest']))
        holds = SubscriptionJournal.work_holds(path, work_digest)
        hold = next((h for h in holds if h['token'] == payload['token']), None)
        if not hold:
            raise ValueError('provider hold changed or belongs to another task')
        SubscriptionJournal(path).release_provider(hold['providerId'], hold['token'], actor=actor, reason=reason)
        return dict(released=True, providerId=hold['providerId'])
    if operation in ('subscription-preview', 'subscription-submit'):
        if (not isinstance(payload, dict) or set(payload) != {'attempt'}
                or not isinstance(payload['attempt'], str) or not payload['attempt']):
            raise ValueError('attempt required')
        from sael.ai.subscription_workbench_bridge import inspect_staged
        return inspect_staged(root, snapshot, profile, task_id, payload['attempt'],
                              actor=actor, reason=reason, submit=operation == 'subscription-submit')
    if operation.startswith('exchange-'):
        import ai_session_exchange as exchange
        if operation == 'exchange-profiles':
            return dict(profiles=exchange.profiles())
        pkg = package(root, snapshot, profile, task_id)
        if operation == 'exchange-export':
            return exchange.export(root, pkg)
        if operation in ('exchange-preview', 'exchange-submit'):
            p = exchange.read_result(root, (payload or {}).get('packageDigest'), pkg)
            return structured_output(root, snapshot, profile, task_id,
                'preview-contract' if operation == 'exchange-preview' else 'submit-contract',
                actor, reason, dg, shard, p)
        raise ValueError('unknown exchange operation')
    if operation.startswith('retry-'):
        import retry_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return retry_workbench.action(root, scope, shard, task, operation, actor, reason, payload or {})
    if operation.startswith('change-'):
        import change_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return change_workbench.action(root, scope, operation, actor, reason, payload or {})
    if operation.startswith('eval-'):
        import evaluation_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return evaluation_workbench.action(root, scope, operation, actor, reason, payload or {})
    if operation.startswith('golden-'):
        import golden_workbench
        return golden_workbench.action(root, operation, actor, reason, payload or {})
    if operation.startswith('mutation-'):
        import mutation_workbench
        return mutation_workbench.action(root, operation, actor, reason, payload or {})
    if operation in ('completion-catalog', 'completion-policy-preview', 'completion-policy-save',
                     'completion-policy-review-preview', 'completion-policy-review', 'completion-evaluate',
                     'completion-history', 'completion-current', 'completion-approve-preview', 'completion-approve',
                     'completion-exception-preview', 'completion-exception-save',
                     'completion-exception-review-preview', 'completion-exception-review'):
        import completion_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return completion_workbench.action(root, scope, operation, actor, reason, payload or {})
    if operation in ('coverage-catalog', 'coverage-start', 'coverage-advance', 'coverage-cancel', 'coverage-resume',
                     'coverage-page', 'coverage-groups', 'coverage-verify', 'coverage-compare', 'coverage-refresh', 'coverage-history'):
        import coverage_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return coverage_workbench.action(root, scope, operation, actor, reason, payload or {})
    if operation in ('finding-source', 'finding-page', 'finding-detail', 'finding-preview', 'finding-apply',
                     'finding-prior', 'finding-stats', 'finding-similar'):
        import finding_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return finding_workbench.action(root, scope, operation, actor, reason, payload or {})
    if operation in ('formal-evidence-preview', 'formal-preview', 'formal-save', 'formal-approve-preview', 'formal-approve',
                     'formal-run', 'formal-page', 'formal-detail', 'formal-retry', 'formal-diagnose'):
        import formal_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return formal_workbench.action(root, scope, operation, actor, reason, payload or {})
    if operation in ('sequence-preview', 'sequence-save', 'sequence-approve-preview', 'sequence-approve',
                     'sequence-generate', 'sequence-page', 'sequence-detail'):
        import sequence_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return sequence_workbench.action(root, scope, operation, actor, reason, payload or {})
    if operation in ('combination-preview', 'combination-save', 'combination-approve-preview', 'combination-approve',
                     'combination-generate', 'combination-page', 'combination-frontier-page', 'combination-frontier-resume', 'combination-spec-page',
                     'combination-graph-groups'):
        import combination_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return combination_workbench.action(root, scope, operation, actor, reason, payload or {})
    if operation in ('graph-from-atoms', 'graph-preview', 'graph-save', 'graph-page', 'graph-history', 'graph-bindings',
                     'graph-rebase-preview', 'graph-rebase', 'graph-explore', 'graph-explore-resume', 'graph-exploration-page',
                     'graph-scan-preview', 'graph-scan-review',
                     'graph-review-preview', 'graph-review'):
        import semantic_graph_workbench
        from origin_workbench import current_scope
        _, scope = current_scope(root, snapshot, profile, shard['plan']['scopeId'])
        return semantic_graph_workbench.action(root, scope, operation, actor, reason, payload or {})
    if operation in ('reference-preview', 'reference-save', 'reference-review-preview', 'reference-review', 'reference-trace', 'reference-detail'):
        import reference_workbench
        ledger = open_shard(root, dg, shard)
        if ledger is None:
            raise ValueError('initialize ledger first')
        try:
            return reference_workbench.action(root, shard, ledger.db, operation, actor, reason, payload)
        finally:
            ledger.close()
    if operation in ('gap-create', 'gap-page', 'gap-input', 'gap-submit', 'gap-transition', 'gap-recheck', 'gap-negative-compare'):
        import review_workbench
        ledger = open_shard(root, dg, shard)
        if ledger is None:
            raise ValueError('initialize ledger first')
        try:
            return review_workbench.action(root, shard, ledger.db, operation, actor, reason, payload)
        finally:
            ledger.close()
    if operation in ('compare-preview', 'compare-save', 'compare-review-preview', 'compare-review', 'compare-page', 'compare-source'):
        import compare_workbench
        ledger = open_shard(root, dg, shard)
        if ledger is None:
            raise ValueError('initialize ledger first')
        try:
            return compare_workbench.action(root, snapshot, profile, shard, ledger, operation, actor, reason, payload)
        finally:
            ledger.close()
    if operation in ('pass-overview', 'pass-matrix', 'pass-package', 'pass-prepare', 'pass-contaminate'):
        import pass_workbench
        ledger = open_shard(root, dg, shard)
        if ledger is None:
            raise ValueError('initialize ledger first')
        try:
            return pass_workbench.action(root, snapshot, profile, task_id, shard, ledger, operation, actor, reason, payload)
        finally:
            ledger.close()
    if operation in ('negative-list', 'negative-preview', 'negative-save', 'negative-packet'):
        import negative_workbench
        ledger = open_shard(root, dg, shard)
        if ledger is None:
            raise ValueError('initialize ledger first')
        try:
            return negative_workbench.action(root, shard, ledger, operation, actor, reason, payload)
        finally:
            ledger.close()
    if operation in ('evidence-preview', 'evidence-refresh', 'evidence-review-preview', 'evidence-review',
                     'evidence-link-preview', 'evidence-link'):
        import evidence_workbench
        ledger = open_shard(root, dg, shard)
        if ledger is None:
            raise ValueError('initialize ledger first')
        try:
            return evidence_workbench.action(root, snapshot, profile, shard, ledger, operation, actor, reason, payload)
        finally:
            ledger.close()
    if operation in ('preview-contract', 'submit-contract'):
        return structured_output(root, snapshot, profile, task_id, operation, actor, reason, dg, shard, payload)
    if operation == 'submit-output':
        raise ValueError('legacy JSONL cannot be committed; use the structured contract')
    if operation == 'preview-output':
        return inspect_output(root, snapshot, profile, task_id, operation, actor, reason, expected_digest, payload)
    if operation == 'resolve-output':
        return resolve_output(root, snapshot, profile, task_id, actor, reason, dg, shard, payload)
    if operation == 'submit' and not _checked:
        raise ValueError('submit through JSONL completeness inspection')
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
            ledger.start(att, gen, now)
        elif operation == 'pause':
            ledger.request_pause(task_id, now)
        elif operation in ('plan-pause', 'plan-resume'):
            plan_id = shard['plan']['planId'] + '-' + dg
            if operation == 'plan-pause':
                ledger.request_plan_pause(plan_id, actor=actor, reason=reason, now=now)
            else:
                ledger.resume_plan(plan_id, actor=actor, reason=reason, now=now)
        elif operation == 'priority-preview':
            if not isinstance(payload, dict) or set(payload) != {'priority'}:
                raise ValueError('priority required')
            preview = ledger.priority_preview(task_id, payload['priority'])
            return dict(preview, before=preview['before'][:100], after=preview['after'][:100],
                        total=len(preview['before']))
        elif operation == 'priority-apply':
            if not isinstance(payload, dict) or set(payload) != {'priority', 'digest'}:
                raise ValueError('priority preview required')
            ledger.set_priority(task_id, payload['priority'], payload['digest'], actor, reason, now)
        elif operation == 'cancel-preview':
            if payload is not None and (not isinstance(payload, dict) or set(payload) != {'offset'}):
                raise ValueError('invalid cancellation impact page')
            return ledger.cancel_impact(task_id, offset=payload['offset'] if payload else 0)
        elif operation == 'cancel':
            if (not isinstance(payload, dict) or set(payload) != {'state', 'generation', 'impactDigest'}
                    or not isinstance(payload['state'], str) or type(payload['generation']) is not int
                    or not isinstance(payload['impactDigest'], str)
                    or not re.fullmatch(r'[a-f0-9]{64}', payload['impactDigest'])):
                raise ValueError('current task state, generation and impact preview required')
            ledger.request_cancel(task_id, now, expected_state=payload['state'], generation=payload['generation'],
                                  actor=actor, reason=reason, impact_digest=payload['impactDigest'])
            if payload['state'] in ('RUNNING', 'LEASED', 'PAUSE_REQUESTED'):
                from sael.ai.subscription_workbench_bridge import request_task_cancel
                try:
                    request_task_cancel(root, snapshot, profile, task_id, payload['generation'], actor=actor, reason=reason)
                except (ValueError, OSError, sqlite3.Error) as exc:
                    # The task lease is already fenced. Stop remains unconfirmed
                    # and must be checked by the operator if forwarding fails.
                    raise ValueError('Task cancellation fenced; worker stop could not be forwarded. Refresh and confirm stop.') from exc
        elif operation == 'confirm-cancel':
            if (not isinstance(payload, dict) or set(payload) != {'attempt', 'generation', 'stopped'}
                    or payload['stopped'] is not True or type(payload['generation']) is not int):
                raise ValueError('explicit external stop confirmation required')
            ledger.confirm_cancel(task_id, payload['attempt'], payload['generation'], now, actor=actor, reason=reason)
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


def locator_ref(oid, source):
    return 'LOC-' + planner.digest([oid, source.get('digest'), source.get('locator')])[:24]


def structured_manifest(root, shard, task, attempt):
    import ai_structured_output as contract
    name = '.sael/coverage/identity.sqlite3'
    path = check_relative_path(root, name)
    for suffix in ('-wal', '-shm'):
        check_relative_path(root, name + suffix)
    db = workbench.readonly(path)
    expected, occurrences = {}, {}
    try:
        for entry in task['primary']:
            oid = entry['occurrenceId']
            source = shard['occurrenceRefs'][oid]
            row = db.execute('SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?',
                             (oid, source['digest'])).fetchone()
            if not row or row[0] is None:
                raise ValueError('source unavailable for contract validation')
            ref = locator_ref(oid, source)
            occurrences[oid] = dict(locators={ref: row[0]}, digest=source['digest'])
            expected[key(entry)] = dict(occurrenceId=oid, perspectiveId=entry['perspectiveId'],
                perspectiveRevision=entry.get('perspectiveRevision', entry.get('packRevision')))
    finally:
        db.close()
    return dict(contractVersion=contract.CONTRACT_VERSION, taskId=task['taskId'], attemptId=attempt,
        scopeDigest=shard['plan']['scopeDigest'], inputDigest=task['inputDigest'], passId=task['passId'],
        expected=expected, occurrences=occurrences, requireScopeEvidence=True)


def structured_output(root, snapshot, profile, task_id, operation, actor, reason, dg, shard, payload):
    import ai_structured_output as contract
    import ai_structured_output_store as storage
    if (not isinstance(payload, dict) or set(payload) - {'attempt', 'generation', 'raw', 'format'} or
        not {'attempt', 'generation', 'raw'} <= set(payload) or not isinstance(payload['raw'], str)):
        raise ValueError('invalid structured output envelope')
    task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    manifest = structured_manifest(root, shard, task, payload['attempt'])
    manifest['leaseGeneration'] = payload['generation']
    raw = payload['raw'].encode('utf-8')
    if len(raw) > contract.Policy().max_total_bytes:
        raise ValueError('structured output too large')
    fmt = payload.get('format', 'jsonl')
    if fmt not in ('jsonl', 'json-array', 'fenced-jsonl'):
        raise ValueError('unsupported adapter format')
    adapter = storage.CapabilityProfile(name='manual-' + fmt, manual_file_output=True,
        accept_json_array=fmt == 'json-array', strip_code_fence=fmt == 'fenced-jsonl')
    normalized, adapter_log, adapter_diagnostics = storage.normalize_output(adapter, payload['raw'], manifest)
    if normalized is None:
        raise ValueError('adapter rejected output: ' + json.dumps(adapter_log))
    result = contract.ingest(normalized, manifest)
    result['adapterLog'] = adapter_log
    result['adapterDiagnostics'] = adapter_diagnostics
    summary = {k: result[k] for k in ('validatorVersion', 'contractVersion', 'artifactDigest', 'headerValid',
               'streamComplete', 'semanticReview', 'counts', 'quarantined', 'diagnostics', 'missing')}
    summary.update(adapterLog=adapter_log, adapterDiagnostics=adapter_diagnostics)
    summary['partialObligations'] = [r['obligationId'] for r in result['accepted']
                                     if r['record']['disposition'] == 'PARTIAL']
    if operation == 'preview-contract':
        return summary
    ledger = open_shard(root, dg, shard)
    if ledger is None:
        raise ValueError('initialize ledger first')
    try:
        owner = ledger.db.execute('SELECT task_id,generation FROM attempts WHERE attempt_id=?',
                                  (payload['attempt'],)).fetchone()
        if not owner or owner['task_id'] != task_id or owner['generation'] != payload['generation']:
            raise ValueError('attempt mismatch')
        from pass_workbench import require_prepared
        require_prepared(ledger, shard, task, payload['attempt'])
        stream_schema = storage.SCHEMA_PATH.with_name('ai-structured-stream-candidate.schema.json')
        schema_digest = planner.digest([storage.schema_digest(), storage.schema_digest(stream_schema)])
        ledger.db.execute('''CREATE TABLE IF NOT EXISTS structured_checks (
            attempt TEXT PRIMARY KEY, raw BLOB NOT NULL, digest TEXT NOT NULL, schema_digest TEXT NOT NULL,
            validator TEXT NOT NULL, generation INTEGER NOT NULL, result TEXT NOT NULL)''')
        prior = ledger.db.execute('SELECT digest,schema_digest,validator,generation FROM structured_checks WHERE attempt=?',
                                  (payload['attempt'],)).fetchone()
        binding = (storage.sha256(raw), schema_digest,
                   result['validatorVersion'] + ':' + storage.ADAPTER_VERSION + ':' + fmt, payload['generation'])
        if prior and tuple(prior) != binding:
            raise ValueError('attempt already has different structured output')
        ledger.db.execute('INSERT OR IGNORE INTO structured_checks VALUES(?,?,?,?,?,?,?)',
            (payload['attempt'], raw, *binding, json.dumps(result, ensure_ascii=False)))
        values = {}
        for accepted in result['accepted']:
            record = accepted['record']
            if record['disposition'] == 'PARTIAL':
                continue
            oid = record['occurrenceId']
            lk = accepted['obligationId']
            values[lk] = dict(obligationId=lk, inputDigest=task['inputDigest'],
                evidence=[dict(occurrenceId=oid, digest=shard['occurrenceRefs'][oid]['digest'])],
                outputRecord=record, semanticReview='PENDING')
        if not result['headerValid'] or not values:
            return dict(inspection=summary, registration='QUARANTINED')
        committed = action(root, snapshot, profile, task_id, 'submit', actor, reason, dg,
            dict(attempt=payload['attempt'], generation=payload['generation'], inputDigest=task['inputDigest'],
                 results=values), _checked=True)
        return dict(inspection=summary, registration=committed)
    finally:
        ledger.close()


def output_manifest(shard, task, attempt):
    import output_completeness as checker
    expected, ledger_keys = [], {}
    for entry in task['primary']:
        e = dict(sourceOccurrenceId=entry['occurrenceId'], perspectiveId=entry['perspectiveId'],
                 version=str(entry.get('perspectiveRevision', entry.get('packRevision'))), passId=task['passId'],
                 denominatorProvisional=True)
        expected.append(e)
        ledger_keys[checker.key_id(checker.obligation_key(e))] = key(entry)
    manifest = dict(taskId=task['taskId'], attemptId=attempt, expected=expected,
        inputDigest=task['inputDigest'], scopeDigest=shard['plan']['scopeDigest'],
        sourceDigests={e['occurrenceId']: shard['occurrenceRefs'][e['occurrenceId']]['digest']
                       for e in task['primary']})
    return manifest, ledger_keys


def inspect_output(root, snapshot, profile, task_id, operation, actor, reason, expected_digest, payload):
    import output_completeness as checker
    from output_completeness_store import OutputStore
    dg, shard = load(root, snapshot, profile, task_id)
    if dg != expected_digest or not isinstance(payload, dict) or set(payload) != {
            'attempt', 'generation', 'raw', 'finish', 'usage'}:
        raise ValueError('invalid output inspection envelope')
    if not isinstance(payload['raw'], str) or len(payload['raw'].encode('utf-8')) > 64 * 1024 * 1024:
        raise ValueError('invalid or oversized output')
    task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    manifest, ledger_keys = output_manifest(shard, task, payload['attempt'])
    result = checker.safe_check_output(manifest, payload['raw'], payload['finish'])
    summary = dict(termination=result.get('termination', 'UNKNOWN'), counts=result.get('counts'),
        expectedCount=result.get('expectedCount'), returnedRecordCount=result.get('returnedRecordCount'),
        acceptedCount=len(result.get('acceptedKeys', [])), remaining=result.get('remainingKeys'),
        review=result.get('reviewKeys'), diagnostics=result.get('diagnostics'), status=result.get('status', 'CHECKED'),
        structuralComplete=result.get('structuralComplete', False), inputResultDigest=result.get('inputResultDigest'))
    if operation == 'preview-output' or result.get('status') == 'BLOCKED':
        return summary
    ledger = open_shard(root, dg, shard)
    if ledger is None:
        raise ValueError('initialize ledger first')
    try:
        owner = ledger.db.execute('SELECT task_id,generation FROM attempts WHERE attempt_id=?',
                                  (payload['attempt'],)).fetchone()
        if not owner or owner['task_id'] != task_id or owner['generation'] != payload['generation']:
            raise ValueError('attempt mismatch')
        db_path = ledger.db.execute('PRAGMA database_list').fetchone()[2]
        store = OutputStore(db_path)
        try:
            store.save_check(manifest, payload['raw'], payload['finish'], result,
                             planner.RESULT_CONTRACT_VERSION, payload['usage'])
        finally:
            store.close()
        values = {}
        for k, record in result['acceptedRecords'].items():
            lk = ledger_keys[k]
            values[lk] = dict(obligationId=lk, inputDigest=task['inputDigest'], evidence=record['evidence'],
                              outputRecord=record)
        committed = action(root, snapshot, profile, task_id, 'submit', actor, reason, dg,
            dict(attempt=payload['attempt'], generation=payload['generation'], inputDigest=task['inputDigest'],
                 results=values), _checked=True)
        return dict(inspection=summary, registration=committed)
    finally:
        ledger.close()


def resolve_output(root, snapshot, profile, task_id, actor, reason, dg, shard, payload):
    import output_completeness as checker
    from output_completeness_store import OutputStore
    if not isinstance(payload, dict) or set(payload) != {'attempt', 'diagnostic', 'certainty'}:
        raise ValueError('invalid diagnostic review')
    ledger = open_shard(root, dg, shard)
    if ledger is None:
        raise ValueError('ledger unavailable')
    try:
        store = OutputStore(ledger.db.execute('PRAGMA database_list').fetchone()[2])
        try:
            row = store.db.execute('SELECT * FROM output_contracts WHERE task_id=? AND attempt_id=?',
                                   (task_id, payload['attempt'])).fetchone()
            if not row:
                raise ValueError('output contract not found')
            task = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
            manifest, _ = output_manifest(shard, task, payload['attempt'])
            result = checker.check_output(manifest, row['raw_output'], json.loads(row['finish']) if row['finish'] else None)
            for h in store.db.execute('SELECT * FROM diagnostic_resolutions WHERE task_id=? AND attempt_id=? ORDER BY id',
                                      (task_id, payload['attempt'])):
                result = checker.resolve_diagnostic(result, h['diagnostic_id'], h['to_certainty'],
                                                    h['actor'], h['note'], h['at'])
            result = store.resolve(result, payload['diagnostic'], payload['certainty'], actor, reason, str(time.time()))
            return dict(diagnostics=result['diagnostics'], remaining=result['remainingKeys'], review=result['reviewKeys'],
                        counts=result['counts'], complete=result['complete'])
        finally:
            store.close()
    finally:
        ledger.close()


def package(root, snapshot, profile, task_id):
    dg, shard = load(root, snapshot, profile, task_id)
    t = next(t for t in shard['plan']['tasks'] if t['taskId'] == task_id)
    ledger = open_shard(root, dg, shard, readonly=True)
    state = {}
    if ledger is None:
        remaining = {key(e) for e in t['primary']}
    else:
        try:
            row = ledger.db.execute('SELECT attempt_id,lease_gen FROM tasks WHERE task_id=?', (task_id,)).fetchone()
            if row:
                state = dict(attempt=row['attempt_id'], generation=row['lease_gen'])
            remaining = set(ledger.remaining(task_id))
        finally:
            ledger.close()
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
                ref['locatorRef'] = locator_ref(oid, ref)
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
    pkg['contractHeader'] = dict(type='header', contractVersion=planner.RESULT_CONTRACT_VERSION,
        taskId=task_id, attemptId=state.get('attempt'), scopeDigest=shard['plan']['scopeDigest'],
        inputDigest=t['inputDigest'], passId=t['passId'])
    pkg['packageDigest'] = planner.digest(pkg)
    return pkg
