"""Agent task DAG/state contract (docs/85 7.2, state machine of docs/35) and scheduler rules (docs/85 7.3).
In-memory and pure decisions; no I/O, no model calls."""
from dataclasses import asdict, dataclass, replace
from copy import deepcopy
from math import isfinite
from threading import RLock
from typing import Optional

ROLES = frozenset({"inventory", "author", "linker", "planner", "counter_reviewer", "integrator", "validator", "human"})
STATUSES = frozenset({"queued", "running", "proposed", "needs_review", "blocked", "failed", "canceled", "stale",
                      "reviewed", "partial"})
GENERATION_ROLES = frozenset({"author", "linker", "planner"})
# Statuses whose output may be consumed ("valid"); the reviewed requirement is a separate, explicit mode.
VALID_STATUSES = frozenset({"proposed", "needs_review", "reviewed"})
REQUIRE_MODES = frozenset({"valid", "reviewed", "valid_or_blocked"})
COMMIT_STATUSES = frozenset({"proposed", "needs_review", "blocked", "failed", "canceled"})
NEEDS_INPUT_TARGETS = frozenset({"blocked", "needs_review"})

UNKNOWN = "unknown"
VALID_ARTIFACT_STATES = VALID_STATUSES
DEFAULT_WORKERS, DEFAULT_RETRIES, DEFAULT_TIMEOUT_S = 2, 3, 120
FORBIDDEN_CAPABILITIES = frozenset({"shell", "canonical_write", "external_exec"})


class OrchestrationError(ValueError):
    def __init__(self, code, message):
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class Dependency:
    taskId: str
    require: str = "valid"


@dataclass(frozen=True)
class AgentTask:
    id: str
    priority: int = 0
    registered_at: float = 0
    state: str = "queued"
    dependencies: tuple = ()
    reviewed_dependencies: frozenset = frozenset()
    attempts: int = 0
    cost: int = 0
    reason: Optional[str] = None
    role: str = None
    taskKind: str = None
    targetKey: str = None
    inputDigest: str = None
    contextManifestRef: str = None
    attemptPolicy: dict = None
    budgetRef: str = None
    revision: int = 0
    leaseToken: str = None
    leaseUntil: str = None
    outputRefs: tuple = ()
    diagnostics: tuple = ()
    snapshotId: str = None
    profileId: str = None
    modelVersion: str = None
    promptVersion: str = None

    @property
    def status(self):
        return self.state


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise OrchestrationError("invalid_field", f"{name} must be a non-empty string")
    return value


def _dependency(item):
    dep = item if isinstance(item, Dependency) else Dependency(**item) if isinstance(item, dict) else None
    if dep is None:
        raise OrchestrationError("invalid_dependency", "dependency must be Dependency or dict")
    _text(dep.taskId, "dependency.taskId")
    if dep.require not in REQUIRE_MODES:
        raise OrchestrationError("invalid_dependency", f"unknown require mode {dep.require!r}")
    return dep


def _validated(task):
    for name in ("id", "taskKind", "targetKey", "inputDigest", "contextManifestRef", "budgetRef"):
        _text(getattr(task, name), name)
    provenance = ("snapshotId", "profileId", "modelVersion", "promptVersion")
    if any(getattr(task, key) is not None for key in provenance):
        for key in provenance:
            _text(getattr(task, key), key)
    if task.role not in ROLES:
        raise OrchestrationError("invalid_role", f"unknown role {task.role!r}")
    if (type(task.priority) is not int or type(task.cost) is not int or task.cost < 0
            or type(task.registered_at) not in (int, float) or not isfinite(task.registered_at)):
        raise OrchestrationError("invalid_field", "priority, cost or registration time is invalid")
    policy = task.attemptPolicy
    max_attempts = policy.get("maxAttempts") if isinstance(policy, dict) else None
    if type(max_attempts) is not int or max_attempts < 1:
        raise OrchestrationError("invalid_attempt_policy", "attemptPolicy.maxAttempts must be an integer >= 1")
    deps = tuple(_dependency(d) for d in task.dependencies)
    if len({d.taskId for d in deps}) != len(deps) or task.id in {d.taskId for d in deps}:
        raise OrchestrationError("invalid_dependency", f"duplicate or self dependency in {task.id}")
    if task.state != "queued" or task.revision or task.attempts:
        raise OrchestrationError("invalid_field", "new tasks must start queued with revision 0 and no attempts")
    if task.leaseToken is not None or task.leaseUntil is not None or task.outputRefs or task.diagnostics:
        raise OrchestrationError("invalid_field", "new tasks cannot contain leases or results")
    return replace(task, dependencies=deps, attemptPolicy=deepcopy(policy))


class Orchestrator:
    def __init__(self):
        self._lock = RLock()
        self._tasks = {}
        self._log = []

    def add_tasks(self, tasks):
        """Register tasks atomically. Cycles, unknown dependencies and duplicate ids reject the whole batch."""
        with self._lock:
            batch = {}
            for task in tasks:
                task = _validated(task)
                if task.id in self._tasks or task.id in batch:
                    raise OrchestrationError("duplicate_task", task.id)
                batch[task.id] = task
            merged = {**self._tasks, **batch}
            for task in batch.values():
                for dep in task.dependencies:
                    if dep.taskId not in merged:
                        raise OrchestrationError("unknown_dependency", f"{task.id} -> {dep.taskId}")
                    if task.role == "counter_reviewer" and merged[dep.taskId].role in GENERATION_ROLES:
                        raise OrchestrationError("independence_violation",
                                                 f"counter_reviewer {task.id} must not depend on generation task {dep.taskId}")
            self._check_acyclic(merged)
            for task in batch.values():
                if task.role == "counter_reviewer":
                    pending = [d.taskId for d in task.dependencies]
                    seen = set()
                    while pending:
                        dep_id = pending.pop()
                        if dep_id in seen:
                            continue
                        seen.add(dep_id)
                        upstream = merged[dep_id]
                        if upstream.role in GENERATION_ROLES or upstream.role == "integrator":
                            raise OrchestrationError("independence_violation",
                                                     f"{task.id} indirectly references {dep_id}")
                        pending.extend(d.taskId for d in upstream.dependencies)
                if task.role == "integrator":
                    upstream = [merged[d.taskId] for d in task.dependencies]
                    generators = [t for t in upstream if t.role in GENERATION_ROLES]
                    counters = [t for t in upstream if t.role == "counter_reviewer"]
                    if not generators or not counters:
                        raise OrchestrationError("missing_review_side", task.id)
                    if any(t.inputDigest != task.inputDigest or t.targetKey != task.targetKey
                           for t in generators + counters):
                        raise OrchestrationError("input_mismatch", task.id)
            self._tasks = merged
            return tuple(batch)

    @staticmethod
    def _check_acyclic(tasks):
        indegree = {tid: len(t.dependencies) for tid, t in tasks.items()}
        children = {}
        for tid, t in tasks.items():
            for dep in t.dependencies:
                children.setdefault(dep.taskId, []).append(tid)
        stack = [tid for tid, n in indegree.items() if n == 0]
        seen = 0
        while stack:
            tid = stack.pop()
            seen += 1
            for child in children.get(tid, ()):
                indegree[child] -= 1
                if indegree[child] == 0:
                    stack.append(child)
        if seen != len(tasks):
            cyclic = sorted(tid for tid, n in indegree.items() if n > 0)
            raise OrchestrationError("dependency_cycle", ", ".join(cyclic))

    def get(self, task_id):
        with self._lock:
            return deepcopy(self._tasks[task_id])

    def attempt_log(self, task_id=None):
        with self._lock:
            return tuple(deepcopy(e) for e in self._log if task_id is None or e["taskId"] == task_id)

    def _append(self, task, event, **extra):
        self._log.append({"seq": len(self._log), "taskId": task.id, "event": event, "revision": task.revision,
                          "attempt": task.attempts, **extra})

    def dependency_satisfied(self, task_id):
        """True only when every dependency satisfies its own require mode against the dependency's current state."""
        with self._lock:
            return all(self._satisfied(d) for d in self._tasks[task_id].dependencies)

    def _satisfied(self, dep):
        upstream = self._tasks[dep.taskId]
        if dep.require == "reviewed":
            return upstream.status == "reviewed" and bool(upstream.outputRefs)
        if upstream.status in VALID_STATUSES and upstream.outputRefs:
            return True
        return dep.require == "valid_or_blocked" and upstream.status == "blocked" and bool(upstream.diagnostics)

    def checkpoint(self):
        """Export tasks and the append-only attempt log together as JSON-compatible data."""
        with self._lock:
            tasks = []
            for task in self._tasks.values():
                row = asdict(task)
                row["reviewed_dependencies"] = sorted(task.reviewed_dependencies)
                tasks.append(row)
            return dict(tasks=tasks, attemptLog=[dict(entry) for entry in self._log])

    @classmethod
    def restore(cls, checkpoint):
        """Restore a trusted local checkpoint; invalidate outstanding worker leases."""
        obj = cls()
        for row in checkpoint["tasks"]:
            data = deepcopy(row)
            data["dependencies"] = tuple(_dependency(d) for d in data["dependencies"])
            data["reviewed_dependencies"] = frozenset(data["reviewed_dependencies"])
            data["outputRefs"] = tuple(data["outputRefs"])
            data["diagnostics"] = tuple(data["diagnostics"])
            task = AgentTask(**data)
            if task.id in obj._tasks or task.state not in STATUSES:
                raise OrchestrationError("invalid_checkpoint", task.id)
            obj._tasks[task.id] = task
        for task in obj._tasks.values():
            if any(d.taskId not in obj._tasks for d in task.dependencies):
                raise OrchestrationError("invalid_checkpoint", task.id)
        obj._check_acyclic(obj._tasks)
        obj._log = [dict(entry) for entry in checkpoint["attemptLog"]]
        if any(entry.get("seq") != i or entry.get("taskId") not in obj._tasks
               for i, entry in enumerate(obj._log)):
            raise OrchestrationError("invalid_checkpoint", "invalid attempt log")
        for task in tuple(obj._tasks.values()):
            if task.state == "running":
                exhausted = task.attempts >= task.attemptPolicy["maxAttempts"]
                obj._put(replace(task, state="failed" if exhausted else "queued",
                                 leaseToken=None, leaseUntil=None, reason="lease_lost"),
                         "lease_lost")
        return obj

    def ready(self):
        with self._lock:
            return tuple(t.id for t in self._tasks.values()
                         if t.status == "queued" and all(self._satisfied(d) for d in t.dependencies))

    def _cas(self, task_id, expected_revision):
        task = self._tasks.get(task_id)
        if task is None:
            raise OrchestrationError("unknown_task", task_id)
        if task.revision != expected_revision:
            raise OrchestrationError("revision_conflict", f"{task_id}: expected {expected_revision}, actual {task.revision}")
        return task

    def _put(self, task, event, **extra):
        task = deepcopy(replace(task, revision=task.revision + 1))
        self._tasks[task.id] = task
        self._append(task, event, **extra)
        return deepcopy(task)

    def acquire(self, task_id, expected_revision, lease_token, now, lease_until):
        """queued -> running. The attempt count is incremented at acquisition."""
        _text(lease_token, "lease_token")
        if any(type(v) not in (int, float) or not isfinite(v) for v in (now, lease_until)) or not lease_until > now:
            raise OrchestrationError("invalid_lease", "lease_until must be later than now")
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.status != "queued":
                raise OrchestrationError("invalid_transition", f"{task.status} -> running")
            if not all(self._satisfied(d) for d in task.dependencies):
                raise OrchestrationError("dependencies_not_ready", task_id)
            if task.attempts >= task.attemptPolicy["maxAttempts"]:
                raise OrchestrationError("retry_exhausted", task_id)
            task = replace(task, state="running", attempts=task.attempts + 1, leaseToken=lease_token,
                           leaseUntil=lease_until, reason=None)
            return self._put(task, "acquired", leaseToken=lease_token)

    def renew_lease(self, task_id, expected_revision, lease_token, now, lease_until):
        """Extend a live attempt's lease without changing its identity or attempt count."""
        if any(type(v) not in (int, float) or not isfinite(v) for v in (now, lease_until)):
            raise OrchestrationError("invalid_lease", "lease times must be finite")
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.status != "running" or task.leaseToken != lease_token or now > task.leaseUntil:
                raise OrchestrationError("lease_rejected", task_id)
            if lease_until <= task.leaseUntil or lease_until <= now:
                raise OrchestrationError("invalid_lease", "renewal must extend the lease")
            return self._put(replace(task, leaseUntil=lease_until), "lease_renewed", leaseToken=lease_token)

    def commit(self, task_id, expected_revision, lease_token, now, status, *, outputRefs=(), diagnostics=(),
               reason=None, needs_input_as="blocked"):
        """running -> proposed/needs_review/blocked/failed/canceled; requires the live lease token.
        The legacy 'needs_input' status is normalised to a blocked or needs_review reason."""
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.status != "running" or task.leaseToken != lease_token or not now <= task.leaseUntil:
                self._append(task, "commit_rejected", leaseToken=lease_token)
                raise OrchestrationError("lease_rejected", f"{task_id}: token mismatch, expired lease or not running")
            if status == "needs_input":
                if needs_input_as not in NEEDS_INPUT_TARGETS:
                    raise OrchestrationError("invalid_transition", f"needs_input cannot map to {needs_input_as!r}")
                status, reason = needs_input_as, "needs_input"
            if status not in COMMIT_STATUSES:
                raise OrchestrationError("invalid_transition", f"running -> {status}")
            for name, values in (("outputRefs", outputRefs), ("diagnostics", diagnostics)):
                keys = [v.get("id") if isinstance(v, dict) else v for v in values] if isinstance(values, (list, tuple)) else []
                if (not isinstance(values, (list, tuple)) or any(not isinstance(v, str) or not v.strip() for v in keys)
                        or len(keys) != len(set(keys))):
                    raise OrchestrationError("invalid_field", name + " must contain unique non-empty references")
            if status == "blocked" and not diagnostics:
                raise OrchestrationError("missing_diagnostics", "blocked requires an explicit diagnostic")
            if status in ("proposed", "needs_review") and not outputRefs:
                raise OrchestrationError("missing_output", f"{status} requires outputRefs")
            task = replace(task, state=status, leaseToken=None, leaseUntil=None, reason=reason,
                           outputRefs=tuple(outputRefs), diagnostics=task.diagnostics + tuple(diagnostics))
            return self._put(task, "committed", to=status)

    def expire_leases(self, now):
        """running with an expired lease -> queued (or failed once the attempt limit is used up)."""
        with self._lock:
            changed = []
            for task in list(self._tasks.values()):
                if task.status == "running" and task.leaseUntil < now:
                    exhausted = task.attempts >= task.attemptPolicy["maxAttempts"]
                    to = "failed" if exhausted else "queued"
                    diag = task.diagnostics + (("retry_exhausted",) if exhausted else ())
                    task = replace(task, state=to, leaseToken=None, leaseUntil=None, reason="lease_expired", diagnostics=diag)
                    changed.append(self._put(task, "lease_expired", to=to).id)
            return tuple(changed)

    def review(self, task_id, expected_revision, actor):
        """proposed/needs_review -> reviewed. Only a human may approve."""
        if actor != "human":
            raise OrchestrationError("approval_denied", "only a human may mark a task reviewed")
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.status not in ("proposed", "needs_review"):
                raise OrchestrationError("invalid_transition", f"{task.status} -> reviewed")
            return self._put(replace(task, state="reviewed", reason=None), "reviewed", actor=actor)

    def retry(self, task_id, expected_revision):
        """Explicit retry: blocked/failed/canceled -> queued, refused once attempts reached the policy limit."""
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.status not in ("blocked", "failed", "canceled"):
                raise OrchestrationError("invalid_transition", f"{task.status} -> queued")
            if task.attempts >= task.attemptPolicy["maxAttempts"]:
                raise OrchestrationError("retry_exhausted", task_id)
            return self._put(replace(task, state="queued", reason=None), "retried")

    def mark_stale(self, task_id, expected_revision, new_input_digest=None):
        """Any state -> stale after the input version changed. Output and logs are kept."""
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.status == "stale":
                raise OrchestrationError("invalid_transition", "already stale")
            if new_input_digest is not None and new_input_digest == task.inputDigest:
                raise OrchestrationError("not_stale", "input digest unchanged")
            return self._put(replace(task, state="stale", leaseToken=None, leaseUntil=None, reason="input_changed"),
                             "stale", newInputDigest=new_input_digest)

    def cancel(self, task_id, expected_revision, reason):
        """Cancel a task with a CAS revision, invalidating any outstanding lease."""
        _text(reason, "cancel reason")
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.state in ("canceled", "stale", "reviewed"):
                raise OrchestrationError("invalid_transition", f"{task.state} -> canceled")
            return self._put(replace(task, state="canceled", leaseToken=None, leaseUntil=None,
                                     reason=reason), "canceled")


@dataclass(frozen=True)
class SchedulerConfig:
    workers: int = DEFAULT_WORKERS
    max_retries: int = DEFAULT_RETRIES
    timeout_s: int = DEFAULT_TIMEOUT_S
    # The spec does not say whether a larger priority number runs first, nor the
    # aging threshold or backoff values; None means "unknown", never a guess.
    priority_order: Optional[str] = None
    aging_after_s: Optional[float] = None
    backoff_base_s: Optional[float] = None
    backoff_cap_s: Optional[float] = None


def config_for_provider(provider_limits=None, **overrides):
    """Initial candidates, lowered (never raised) by provider-declared limits."""
    limits = provider_limits or {}
    cfg = SchedulerConfig(**overrides)
    values = {}
    for field_name, key in (("workers", "max_workers"), ("max_retries", "max_retries"),
                            ("timeout_s", "timeout_s")):
        cap = limits.get(key)
        if cap is not None:
            if type(cap) is not int or cap < 1:
                raise ValueError(f"invalid provider limit {key}")
            values[field_name] = min(getattr(cfg, field_name), cap)
    return replace(cfg, **values)


def _dep_id(d):
    return d.taskId if isinstance(d, Dependency) else d


def detect_cycle(tasks):
    """Return a task id on a dependency cycle (or unknown dependency), else None."""
    ids = {t.id for t in tasks}
    deps = {t.id: tuple(_dep_id(d) for d in t.dependencies) for t in tasks}
    for t in tasks:
        for d in deps[t.id]:
            if d not in ids:
                return d
    color = {}
    for root in deps:
        stack = [(root, iter(deps[root]))]
        color.setdefault(root, 1)
        while stack:
            node, it = stack[-1]
            for nxt in it:
                if color.get(nxt) == 1:
                    return nxt
                if nxt not in color:
                    color[nxt] = 1
                    stack.append((nxt, iter(deps[nxt])))
                    break
            else:
                color[node] = 2
                stack.pop()
    return None


def _check_dag(tasks):
    bad = detect_cycle(tasks)
    if bad is not None:
        raise ValueError(f"dependency cycle or unknown dependency: {bad}")


def dependency_status(task, by_id):
    """'satisfied' | 'failed' | 'waiting'. Only a failed dependency fails downstream."""
    waiting = False
    for item in task.dependencies:
        d = _dep_id(item)
        dep = by_id[d]
        mode = item.require if isinstance(item, Dependency) else "valid"
        if d in task.reviewed_dependencies:
            mode = "reviewed"
        if dep.state == "failed" or (dep.state == "blocked" and dep.reason == "dependency_failed"):
            return "failed"
        valid = bool(dep.outputRefs) and dep.state in VALID_ARTIFACT_STATES
        if mode == "reviewed":
            valid = dep.state == "reviewed" and bool(dep.outputRefs)
        elif mode == "valid_or_blocked" and dep.state == "blocked" and dep.diagnostics:
            valid = True
        if not valid:
            waiting = True
    return "waiting" if waiting else "satisfied"


def propagate_blocked(tasks):
    """Mark queued tasks with a failed dependency blocked (transitively); others untouched."""
    _check_dag(tasks)
    cur = {t.id: t for t in tasks}
    changed = True
    while changed:
        changed = False
        for t in list(cur.values()):
            if t.state == "queued" and dependency_status(t, cur) == "failed":
                cur[t.id] = replace(t, state="blocked", reason="dependency_failed")
                changed = True
    return [cur[t.id] for t in tasks]


def sort_key(task, order):
    return (-task.priority if order == "high_first" else task.priority, task.registered_at, task.id)


def select_ready(tasks, config, running=0, now=None):
    """Return (selected, aging_candidates). selected is None if priority_order is unknown."""
    _check_dag(tasks)
    by_id = {t.id: t for t in tasks}
    ready = [t for t in tasks if t.state == "queued" and dependency_status(t, by_id) == "satisfied"]
    aging = None
    if config.aging_after_s is not None and now is not None:
        aging = sorted(t.id for t in ready if now - t.registered_at >= config.aging_after_s)
    if config.priority_order not in ("high_first", "low_first"):
        return None, aging
    slots = max(0, config.workers - running)
    ready.sort(key=lambda t: sort_key(t, config.priority_order))
    return [t.id for t in ready[:slots]], aging


class Budget:
    """Reserve before calling; a failed reservation means partial, not a call."""

    def __init__(self, remaining):
        if type(remaining) is not int or remaining < 0:
            raise ValueError("invalid budget")
        self.remaining = remaining
        self._held = {}

    def reserve(self, task_id, amount):
        if type(amount) is not int or amount < 0 or task_id in self._held:
            raise ValueError("invalid reservation")
        if amount > self.remaining:
            return False
        self.remaining -= amount
        self._held[task_id] = amount
        return True

    def settle(self, task_id, actual):
        if type(actual) is not int or actual < 0 or actual > self._held[task_id]:
            raise ValueError("actual cost must be within the reservation")
        held = self._held.pop(task_id)
        self.remaining += max(0, held - actual)

    def release(self, task_id):
        self.remaining += self._held.pop(task_id)


def start_task(task, budget):
    """Reserve budget; return the task as running, or as partial when budget is short."""
    if task.state != "queued":
        raise ValueError("only queued tasks start")
    if not budget.reserve(task.id, task.cost):
        return replace(task, state="partial", reason="budget_exhausted"), False
    return replace(task, state="running", attempts=task.attempts + 1), True


def backoff_delay(attempt, config):
    """Capped exponential delay; None (unknown) when base/cap are not configured."""
    if config.backoff_base_s is None or config.backoff_cap_s is None:
        return None
    return min(config.backoff_cap_s, config.backoff_base_s * 2 ** max(0, attempt - 1))


def decide_outcome(task, outcome, config):
    """outcome: 'ok' | 'rate_limited' | 'malformed' | 'insufficient_evidence' | other.
    Returns (new_task, retry_delay_s). Unclassified failures are not retried or guessed."""
    if outcome == "ok":
        return replace(task, state="proposed", reason=None), None
    if outcome == "insufficient_evidence":
        return replace(task, state="blocked", reason="needs_input"), None
    if outcome in ("rate_limited", "malformed"):
        if task.attempts > config.max_retries:
            return replace(task, state="failed", reason="retry_limit"), None
        reason = "backoff" if outcome == "rate_limited" else "repair_retry"
        delay = backoff_delay(task.attempts, config) if outcome == "rate_limited" else 0
        return replace(task, state="queued", reason=reason), delay
    return replace(task, state="failed", reason=UNKNOWN), None


def snapshot(tasks, artifacts, cursor):
    return {"tasks": [asdict(t) | {"reviewed_dependencies": sorted(t.reviewed_dependencies)}
                      for t in tasks],
            "artifacts": dict(artifacts), "cursor": cursor}


def resume(snap):
    """Restore tasks; running tasks return to queued (lease lost); nothing is dropped."""
    tasks = []
    for d in snap["tasks"]:
        d = dict(d, dependencies=tuple(_dependency(dep) if isinstance(dep, dict) else dep
                                       for dep in d["dependencies"]),
                 reviewed_dependencies=frozenset(d["reviewed_dependencies"]))
        if d["state"] == "running":
            d.update(state="queued", leaseToken=None, leaseUntil=None, reason="lease_lost")
        tasks.append(AgentTask(**d))
    return tasks, dict(snap["artifacts"]), snap["cursor"]


def authorize_model_request(capabilities):
    """Models get no shell or canonical-write capability."""
    denied = sorted(set(capabilities) & FORBIDDEN_CAPABILITIES)
    return (False, denied) if denied else (True, [])
