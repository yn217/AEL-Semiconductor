"""SEC-027: unprocessed-obligation requeue planner and adaptive task scheduler (candidate spec).

Input is the expected set E and the Gate view (valid V, approved A, waived-not-applicable X). The remaining sets
are derived by set arithmetic, never from an AI self-report. Reason codes (RTY-*), strategies (STR-*) and limits
live in a versioned policy; every number is a candidate that needs approval after measurement. VALIDATED means
"the requeue result passed the structural check", not "Gate PASS". Nothing here calls an AI, a Solver or a network.
"""
from hashlib import sha256
import json
from math import isfinite

REASONS = tuple('RTY-%03d' % n for n in range(1, 21))
STRATEGIES = ('RESUME', 'RETRY_TRANSIENT', 'SPLIT_SOURCE', 'SPLIT_PERSPECTIVE', 'EXPAND_CONTEXT', 'CHANGE_PROMPT',
              'CHANGE_MODEL', 'BLIND_REVIEW', 'DIFFERENTIAL_REVIEW', 'DETERMINISTIC_CHECK', 'SOLVER_CHECK',
              'HUMAN_REVIEW', 'REPAIR_MODEL', 'REVALIDATE', 'WAIT_RESOURCE')
TERMINAL = ('VALIDATED', 'CANCELLED', 'SUPERSEDED', 'STALE')
SECRET_KEYS = ('secret', 'token', 'password', 'apikey', 'api_key', 'credential')

POLICY = dict(
    revision='POL-001',
    reasonStrategy={
        'RTY-001': 'SPLIT_SOURCE', 'RTY-002': 'SPLIT_SOURCE', 'RTY-003': 'SPLIT_SOURCE', 'RTY-004': 'SPLIT_PERSPECTIVE',
        'RTY-005': 'CHANGE_PROMPT', 'RTY-006': 'CHANGE_PROMPT', 'RTY-007': 'EXPAND_CONTEXT', 'RTY-008': 'EXPAND_CONTEXT',
        'RTY-009': 'DETERMINISTIC_CHECK', 'RTY-010': 'DIFFERENTIAL_REVIEW', 'RTY-011': 'BLIND_REVIEW',
        'RTY-012': 'HUMAN_REVIEW', 'RTY-013': 'DETERMINISTIC_CHECK', 'RTY-014': 'RESUME', 'RTY-015': 'SOLVER_CHECK',
        'RTY-016': 'REPAIR_MODEL', 'RTY-017': 'REVALIDATE', 'RTY-018': 'RESUME', 'RTY-019': 'WAIT_RESOURCE',
        'RTY-020': 'REVALIDATE'},
    transientMax=3, sameStrategyMax=2, obligationAttemptMax=6, backoffBase=2, backoffCap=60, agingPerTick=0.01,
    unknownSeverity=3)


def _need(cond, msg):
    if not cond:
        raise ValueError(msg)


def digest(value):
    return 'sha256-' + sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def remaining_sets(expected, valid, approved=(), not_applicable=()):
    """Processing remainder E-(V|X) and approval remainder E-(A|X) are separate sets."""
    expected = list(expected)
    e, v, a, x = set(expected), set(valid), set(approved), set(not_applicable)
    _need(len(e) == len(expected), 'Expected set contains duplicate obligation ids')
    return dict(processing=sorted(e - (v | x)), approval=sorted(e - (a | x)))


def validate_policy(policy):
    _need(set(policy['reasonStrategy']) <= set(REASONS), 'Policy has an unknown reason code')
    _need(set(policy['reasonStrategy'].values()) <= set(STRATEGIES), 'Policy has an unknown strategy')
    return policy


def plan_requeue(scope, revision, remaining, reasons=None, policy=POLICY, parent=None, chunk_size=10, costs=None,
                 context=None, context_budget=None, active_primary=(), dependencies=None, severity=None):
    """Turn a remainder into task plans. Only remaining obligations become primary; context never counts as done."""
    validate_policy(policy)
    _need(type(chunk_size) is int and chunk_size > 0, 'chunk_size must be a positive integer')
    reasons, costs, context, severity = reasons or {}, costs or {}, context or {}, severity or {}
    def valid_cost(value):
        return (type(value) is int or type(value) is float and isfinite(value)) and value >= 0
    _need(all(valid_cost(v) for v in (*costs.values(), *context.values(), *severity.values())), 'Invalid input cost or severity')
    _need(context_budget is None or valid_cost(context_budget), 'Invalid context budget')
    dependencies = dependencies or {}
    remain = list(remaining)
    _need(len(remain) == len(set(remain)), 'Remaining set contains duplicates')
    active = set(active_primary)
    duplicates = sorted(o for o in remain if o in active)
    todo = sorted(o for o in remain if o not in active)
    groups = {}
    for o in todo:
        codes = list(reasons.get(o) or ['RTY-001'])
        _need(all(c in policy['reasonStrategy'] for c in codes), 'Reason code lacks policy strategy for ' + o)
        groups.setdefault(policy['reasonStrategy'][codes[0]], []).append(o)
    plans = []
    for strategy in sorted(groups):
        ctx_ids = sorted(context) if strategy == 'EXPAND_CONTEXT' else []
        ctx_cost = sum(context[c] for c in ctx_ids)
        chunk, used = [], ctx_cost
        chunks = []
        for o in groups[strategy]:
            c = costs.get(o, 1)
            if chunk and (len(chunk) >= chunk_size or (context_budget is not None and used + c > context_budget)):
                chunks.append(chunk)
                chunk, used = [], ctx_cost
            chunk.append(o)
            used += c
        if chunk:
            chunks.append(chunk)
        for n, primary in enumerate(chunks):
            over = context_budget is not None and ctx_cost + costs.get(primary[0], 1) > context_budget
            seed = dict(scope=scope, revision=revision, strategy=strategy, primary=primary, parent=parent, n=n)
            plans.append(dict(
                requeueId='RQ-' + digest(seed)[7:19].upper(), scopeId=scope, revision=revision, strategy=strategy,
                reasonCodes=sorted({c for o in primary for c in (reasons.get(o) or ['RTY-001'])}),
                reasonsByObligation={o: list(reasons.get(o) or ['RTY-001']) for o in primary},
                parentTaskRef=parent, primary=list(primary), context=ctx_ids, inputDigest=digest(seed),
                policyRevision=policy['revision'], passId=None, priorAnswerRefs=[],
                severity=max([severity.get(o, policy['unknownSeverity']) for o in primary]),
                dependencyObligations=sorted({d for o in primary for d in dependencies.get(o, [])}),
                state='BLOCKED' if over else 'PLANNED', diagnostic='context exceeds budget' if over else None,
                approvalRequired=strategy == 'HUMAN_REVIEW'))
    check_partition(todo, plans)
    return dict(plans=plans, rejectedDuplicates=duplicates)


def check_partition(parent_set, plans):
    """Child primary sets must union to the parent set with no unintended overlap."""
    seen, overlap = set(), set()
    for p in plans:
        for obligation in p['primary']:
            if obligation in seen:
                overlap.add(obligation)
            seen.add(obligation)
    _need(not overlap, 'Overlapping primary obligations: ' + ', '.join(sorted(overlap)))
    _need(set(seen) == set(parent_set), 'Child primary union differs from the parent remainder')
    return True


def handoff_package(task):
    def clean(v):
        if isinstance(v, dict):
            return {k: clean(x) for k, x in v.items() if not any(s in k.lower() for s in SECRET_KEYS)}
        if isinstance(v, list):
            return [clean(x) for x in v]
        return v
    return clean(dict(taskId=task['taskId'], strategy=task['strategy'], primary=task['primary'], context=task['context'],
                      inputDigest=task['inputDigest'], revision=task['revision']))


class RequeueLedger:
    def __init__(self, scope, revision, expected, valid=(), approved=(), not_applicable=(), policy=POLICY, max_workers=2,
                 total_attempt_budget=None):
        self.scope, self.revision, self.policy = scope, revision, validate_policy(policy)
        self.expected = list(expected)
        self.valid, self.approved, self.na = set(valid), set(approved), set(not_applicable)
        self.tasks, self.max_workers, self.total_budget = {}, max_workers, total_attempt_budget
        self.attempts, self.fingerprints, self.fence, self.audit, self.spent = {}, {}, 0, [], 0
        self.paused = False

    def log(self, event, **kw):
        self.audit.append(dict(event=event, **kw))

    def remaining(self):
        return remaining_sets(self.expected, self.valid, self.approved, self.na)

    def active_primary(self):
        return {o for t in self.tasks.values() if t['state'] not in TERMINAL + ('ESCALATED',) for o in t['primary']}

    def add_plans(self, plans, now=0):
        plans = list(plans)
        occupied = self.active_primary()
        expected = set(self.expected)
        for p in plans:
            _need(isinstance(p, dict) and all(k in p for k in ('revision', 'scopeId', 'primary', 'state',
                  'dependencyObligations', 'strategy', 'inputDigest', 'reasonsByObligation')),
                  'Incomplete plan')
            _need(p['revision'] == self.revision and p['scopeId'] == self.scope, 'Plan targets another scope or revision')
            primary = p['primary']
            _need(isinstance(primary, list) and primary and len(primary) == len(set(primary)), 'Invalid primary set')
            _need(set(primary) <= expected, 'Plan contains unknown obligations')
            dup = occupied & set(primary)
            _need(not dup, 'Duplicate dispatch rejected: ' + ', '.join(sorted(dup)))
            occupied.update(primary)
        ids = []
        for p in plans:
            tid = 'TASK-%03d' % (len(self.tasks) + 1)
            state = p['state'] if p['state'] == 'BLOCKED' else 'READY'
            t = dict(p, taskId=tid, state=state, createdAt=now, notBefore=0, lease=None, transientFails=0, strategyFails={},
                     checkpoint=[])
            if state == 'READY' and p['dependencyObligations']:
                t['state'] = 'WAIT_DEPENDENCY'
            self.tasks[tid] = t
            ids.append(tid)
        self._resolve_dependencies()
        return ids

    def _resolve_dependencies(self):
        owner = {o: t['taskId'] for t in self.tasks.values() if t['state'] not in ('SUPERSEDED', 'CANCELLED', 'STALE') for o in t['primary']}
        for t in self.tasks.values():
            if t['state'] != 'WAIT_DEPENDENCY':
                continue
            pending = [d for d in t['dependencyObligations'] if d not in self.valid]
            ups = {owner.get(d) for d in pending}
            if not pending:
                t['state'] = 'READY'
            elif None in ups or t['taskId'] in ups or self._cycle(t['taskId'], owner):
                t['state'], t['diagnostic'] = 'BLOCKED', 'upstream missing or dependency cycle'
            t['dependencyRefs'] = sorted(u for u in ups if u)

    def _cycle(self, start, owner):
        seen, stack = set(), [start]
        while stack:
            cur = stack.pop()
            for d in self.tasks[cur]['dependencyObligations']:
                up = owner.get(d)
                if d in self.valid or up is None:
                    continue
                if up == start:
                    return True
                if up not in seen:
                    seen.add(up)
                    stack.append(up)
        return False

    def priority(self, t, now):
        return t['severity'] + self.policy['agingPerTick'] * (now - t['createdAt'])
    def ready(self, now=0):
        if self.paused:
            return []
        out = [t for t in self.tasks.values() if t['state'] in ('READY', 'RETRY_WAIT') and t['notBefore'] <= now]
        return [t['taskId'] for t in sorted(out, key=lambda t: (-self.priority(t, now), t['taskId']))]

    def lease(self, task_id, worker, now=0, *, lease_seconds=None):
        t = self.tasks[task_id]
        _need(type(now) in (int, float) and isfinite(now), 'Invalid lease time')
        _need(lease_seconds is None or (type(lease_seconds) in (int, float) and isfinite(lease_seconds)
                                       and lease_seconds > 0), 'Invalid lease duration')
        _need(not self.paused, 'Scheduler is paused')
        _need(t['state'] in ('READY', 'RETRY_WAIT') and t['notBefore'] <= now, 'Task is not leasable: ' + t['state'])
        _need(t['revision'] == self.revision, 'Task revision is stale')
        _need(t['strategy'] != 'HUMAN_REVIEW' or worker.startswith('human:'), 'Human judgement cannot be satisfied by a non-human worker')
        _need(sum(1 for x in self.tasks.values() if x['state'] in ('LEASED', 'RUNNING')) < self.max_workers, 'Worker limit reached')
        _need(self.total_budget is None or self.spent < self.total_budget, 'Attempt budget exhausted')
        if t['strategy'] == 'BLIND_REVIEW':
            _need(not t['priorAnswerRefs'], 'Blind pass must not carry prior answers')
        if any(self.attempts.get(o, 0) >= self.policy['obligationAttemptMax']
               for o in t['primary'] if o not in self.valid):
            self._escalate(t, 'obligation attempt limit')
            raise ValueError('Obligation attempt limit reached')
        self.fence += 1
        t['lease'] = dict(worker=worker, fence=self.fence,
                          expiresAt=None if lease_seconds is None else now + lease_seconds)
        t['state'] = 'RUNNING'
        self.spent += 1
        for o in t['primary']:
            self.attempts[o] = self.attempts.get(o, 0) + 1
        self.log('lease', task=task_id, worker=worker, fence=self.fence)
        return self.fence

    def commit(self, task_id, fence, revision, results, *, now=None):
        """Atomic: one bad item rejects the whole commit. Stale revision/lease results never reach the ledger."""
        t = self.tasks[task_id]
        if revision != self.revision or t['revision'] != self.revision:
            t['state'] = 'STALE' if t['state'] not in TERMINAL else t['state']
            self.log('reject_stale_revision', task=task_id)
            raise ValueError('Result is for an old revision')
        _need(t['lease'] and t['lease']['fence'] == fence and t['state'] == 'RUNNING', 'Lease is not current (fencing)')
        self._check_lease_time(t, now)
        ids = list(results)
        _need(len(ids) == len(set(ids)), 'Duplicate result ids')
        _need(set(ids) <= set(t['primary']), 'Result outside primary set: ' + ', '.join(sorted(set(ids) - set(t['primary']))))
        new = [o for o in ids if o not in self.valid]
        self.valid |= set(ids)
        t['lease'] = None
        left = [o for o in t['primary'] if o not in self.valid]
        t['checkpoint'] = sorted(set(t['checkpoint']) | set(ids))
        if not left:
            t['state'] = 'VALIDATED'
        else:
            t['state'] = 'PARTIAL'
            self._after_failure(t, new)
        self._resolve_dependencies()
        self.log('commit', task=task_id, newValid=len(new), left=len(left))
        return dict(newValid=len(new), left=left, state=t['state'])

    def fail(self, task_id, fence, kind, fingerprint, now=0):
        t = self.tasks[task_id]
        _need(t['lease'] and t['lease']['fence'] == fence, 'Lease is not current (fencing)')
        self._check_lease_time(t, now)
        t['lease'] = None
        key = (fingerprint, t['inputDigest'], t['strategy'])
        self.fingerprints[key] = self.fingerprints.get(key, 0) + 1
        if kind == 'transient':
            t['transientFails'] += 1
            if t['transientFails'] > self.policy['transientMax'] or self.fingerprints[key] > self.policy['transientMax']:
                return self._escalate(t, 'transient retry limit')
            t['state'] = 'RETRY_WAIT'
            t['notBefore'] = now + min(self.policy['backoffCap'], self.policy['backoffBase'] ** t['transientFails'])
            return dict(state='RETRY_WAIT', notBefore=t['notBefore'])
        if self.fingerprints[key] > 1 and kind != 'transient':
            return self._escalate(t, 'same failure fingerprint repeated')
        t['state'] = 'PARTIAL'
        return self._after_failure(t, [])

    @staticmethod
    def _check_lease_time(task, now):
        expires = task['lease'].get('expiresAt')
        if expires is not None:
            _need(type(now) in (int, float) and isfinite(now) and now < expires, 'Lease expired or time unavailable')

    def expire_leases(self, now):
        """Release expired workers for retry without accepting their late results."""
        _need(type(now) in (int, float) and isfinite(now), 'Invalid lease time')
        expired = []
        for t in self.tasks.values():
            lease = t['lease']
            if not lease or lease.get('expiresAt') is None or now < lease['expiresAt']:
                continue
            t['lease'] = None
            expired.append(t['taskId'])
            if any(self.attempts.get(o, 0) >= self.policy['obligationAttemptMax']
                   for o in t['primary'] if o not in self.valid):
                self._escalate(t, 'obligation attempt limit')
            else:
                t['state'], t['notBefore'] = 'READY', now
            self.log('lease_expired', task=t['taskId'])
        return expired

    def _escalate(self, t, why):
        t['state'], t['diagnostic'] = 'ESCALATED', why
        self.log('escalate', task=t['taskId'], why=why)
        return dict(state='ESCALATED', why=why)

    def _after_failure(self, t, new):
        left = [o for o in t['primary'] if o not in self.valid]
        sf = self.policy['sameStrategyMax']
        t['strategyFails'][t['strategy']] = t['strategyFails'].get(t['strategy'], 0) + (0 if new else 1)
        if t['strategyFails'][t['strategy']] >= sf or any(self.attempts.get(o, 0) >= self.policy['obligationAttemptMax'] for o in left):
            why = 'no new valid results / attempt limit' if not new else 'attempt limit'
            return self._escalate(t, why)
        if self.total_budget is not None and self.spent >= self.total_budget:
            return self._escalate(t, 'attempt budget exhausted')
        child = plan_requeue(self.scope, self.revision, left, t['reasonsByObligation'], self.policy, t['taskId'],
                             chunk_size=max(1, len(left)))['plans']
        for c in child:
            c['strategy'] = t['strategy'] if t['strategy'] == 'RESUME' else c['strategy']
        t['state'] = 'SUPERSEDED'
        ids = self.add_plans(child)
        for i in ids:
            self.tasks[i]['strategyFails'] = dict(t['strategyFails'])
        return dict(state='SUPERSEDED', children=ids)

    def mark_revision(self, new_revision):
        """A new revision invalidates in-flight work; only fresh plans may commit."""
        if new_revision == self.revision:
            return
        self.log('revision_changed', previous=self.revision, current=new_revision,
                 invalidated=sorted(self.valid | self.approved | self.na))
        self.revision = new_revision
        self.valid.clear()
        self.approved.clear()
        self.na.clear()
        for t in self.tasks.values():
            if t['state'] not in TERMINAL:
                t['state'] = 'STALE'
                t['lease'] = None

    def invalidate(self, ids):
        self.valid -= set(ids)

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def cancel(self, task_id):
        t = self.tasks[task_id]
        t['state'], t['lease'] = 'CANCELLED', None

    def independent_passes(self, perspective_key='passId'):
        return len({t[perspective_key] for t in self.tasks.values()
                    if t['state'] == 'VALIDATED' and t['revision'] == self.revision and t[perspective_key]})

    def stats(self):
        e, rem = len(self.expected), self.remaining()['processing']
        done = len((self.valid | self.na) & set(self.expected))
        by_reason = {}
        for t in self.tasks.values():
            for o, codes in t['reasonsByObligation'].items():
                if o in rem:
                    for c in codes:
                        by_reason[c] = by_reason.get(c, 0) + 1
        return dict(expected=e, covered=done, coverage=done / e if e else None, remaining=len(rem), attempts=self.spent,
                    byReason=by_reason, escalated=sorted(t['taskId'] for t in self.tasks.values() if t['state'] == 'ESCALATED'),
                    complete=bool(e) and not rem)
