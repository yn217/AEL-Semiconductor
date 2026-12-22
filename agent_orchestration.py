"""Agent task DAG and state contract (docs/85 7.2, state machine of docs/35). In-memory, no I/O."""
from dataclasses import dataclass, replace
from threading import RLock

ROLES = frozenset({"inventory", "author", "linker", "planner", "counter_reviewer", "integrator", "validator", "human"})
STATUSES = frozenset({"queued", "running", "proposed", "needs_review", "blocked", "failed", "canceled", "stale", "reviewed"})
GENERATION_ROLES = frozenset({"author", "linker", "planner"})
# Statuses whose output may be consumed ("valid"); the reviewed requirement is a separate, explicit mode.
VALID_STATUSES = frozenset({"proposed", "needs_review", "reviewed"})
REQUIRE_MODES = frozenset({"valid", "reviewed", "valid_or_blocked"})
COMMIT_STATUSES = frozenset({"proposed", "needs_review", "blocked", "failed", "canceled"})
NEEDS_INPUT_TARGETS = frozenset({"blocked", "needs_review"})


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
    role: str
    taskKind: str
    targetKey: str
    inputDigest: str
    contextManifestRef: str
    attemptPolicy: dict
    budgetRef: str
    dependencies: tuple = ()
    status: str = "queued"
    revision: int = 0
    attempts: int = 0
    leaseToken: str = None
    leaseUntil: str = None
    reason: str = None
    outputRefs: tuple = ()
    diagnostics: tuple = ()


def _text(value, name):
    if not isinstance(value, str) or not value:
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
    if task.role not in ROLES:
        raise OrchestrationError("invalid_role", f"unknown role {task.role!r}")
    policy = task.attemptPolicy
    max_attempts = policy.get("maxAttempts") if isinstance(policy, dict) else None
    if type(max_attempts) is not int or max_attempts < 1:
        raise OrchestrationError("invalid_attempt_policy", "attemptPolicy.maxAttempts must be an integer >= 1")
    deps = tuple(_dependency(d) for d in task.dependencies)
    if len({d.taskId for d in deps}) != len(deps) or task.id in {d.taskId for d in deps}:
        raise OrchestrationError("invalid_dependency", f"duplicate or self dependency in {task.id}")
    if task.status != "queued" or task.revision or task.attempts:
        raise OrchestrationError("invalid_field", "new tasks must start queued with revision 0 and no attempts")
    return replace(task, dependencies=deps)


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
            return self._tasks[task_id]

    def attempt_log(self, task_id=None):
        with self._lock:
            return tuple(dict(e) for e in self._log if task_id is None or e["taskId"] == task_id)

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
            return upstream.status == "reviewed"
        if upstream.status in VALID_STATUSES:
            return True
        return dep.require == "valid_or_blocked" and upstream.status == "blocked" and bool(upstream.diagnostics)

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
        task = replace(task, revision=task.revision + 1)
        self._tasks[task.id] = task
        self._append(task, event, **extra)
        return task

    def acquire(self, task_id, expected_revision, lease_token, now, lease_until):
        """queued -> running. The attempt count is incremented at acquisition."""
        _text(lease_token, "lease_token")
        if not lease_until > now:
            raise OrchestrationError("invalid_lease", "lease_until must be later than now")
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.status != "queued":
                raise OrchestrationError("invalid_transition", f"{task.status} -> running")
            if not all(self._satisfied(d) for d in task.dependencies):
                raise OrchestrationError("dependencies_not_ready", task_id)
            if task.attempts >= task.attemptPolicy["maxAttempts"]:
                raise OrchestrationError("retry_exhausted", task_id)
            task = replace(task, status="running", attempts=task.attempts + 1, leaseToken=lease_token,
                           leaseUntil=lease_until, reason=None)
            return self._put(task, "acquired", leaseToken=lease_token)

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
            if status == "blocked" and not diagnostics:
                raise OrchestrationError("missing_diagnostics", "blocked requires an explicit diagnostic")
            if status in ("proposed", "needs_review") and not outputRefs:
                raise OrchestrationError("missing_output", f"{status} requires outputRefs")
            task = replace(task, status=status, leaseToken=None, leaseUntil=None, reason=reason,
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
                    task = replace(task, status=to, leaseToken=None, leaseUntil=None, reason="lease_expired", diagnostics=diag)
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
            return self._put(replace(task, status="reviewed", reason=None), "reviewed", actor=actor)

    def retry(self, task_id, expected_revision):
        """Explicit retry: blocked/failed/canceled -> queued, refused once attempts reached the policy limit."""
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.status not in ("blocked", "failed", "canceled"):
                raise OrchestrationError("invalid_transition", f"{task.status} -> queued")
            if task.attempts >= task.attemptPolicy["maxAttempts"]:
                raise OrchestrationError("retry_exhausted", task_id)
            return self._put(replace(task, status="queued", reason=None), "retried")

    def mark_stale(self, task_id, expected_revision, new_input_digest=None):
        """Any state -> stale after the input version changed. Output and logs are kept."""
        with self._lock:
            task = self._cas(task_id, expected_revision)
            if task.status == "stale":
                raise OrchestrationError("invalid_transition", "already stale")
            if new_input_digest is not None and new_input_digest == task.inputDigest:
                raise OrchestrationError("not_stale", "input digest unchanged")
            return self._put(replace(task, status="stale", leaseToken=None, leaseUntil=None, reason="input_changed"),
                             "stale", newInputDigest=new_input_digest)
