"""Bounded scheduler for the orchestration state machine. Callers own provider I/O."""
from dataclasses import asdict, replace
from math import isfinite
from threading import RLock
import uuid

from agent_orchestration import Budget, Orchestrator, OrchestrationError, SchedulerConfig, backoff_delay
from agent_orchestration_model import validate_context


class Scheduler:
    def __init__(self, orchestrator, budget, config):
        if (not isinstance(config, SchedulerConfig) or type(config.workers) is not int or config.workers < 1
                or type(config.timeout_s) is not int or config.timeout_s < 1
                or type(config.max_retries) is not int or config.max_retries < 0):
            raise ValueError("invalid scheduler configuration")
        for value in (config.aging_after_s, config.backoff_base_s, config.backoff_cap_s):
            if value is not None and (type(value) not in (int, float) or not isfinite(value) or value < 0):
                raise ValueError("invalid scheduler timing")
        self.engine, self.budget, self.config = orchestrator, budget, config
        self._lock = RLock()
        self._not_before = {}
        self._paused = False

    def materialize_context(self, task_id, manifest, *, capabilities=(), resolve_ref=None, current_digest=None):
        """Validate the manifest before any caller sends references to a provider."""
        if capabilities:
            raise OrchestrationError("context_rejected", "model tool capabilities are not authorized")
        task = self.engine.get(task_id)
        if task.state in ("stale", "canceled") or (current_digest is not None and current_digest != task.inputDigest):
            raise OrchestrationError("context_rejected", "task input is no longer current")
        verdict = validate_context(task, manifest)
        if verdict["status"] != "ok":
            raise OrchestrationError("context_rejected", ",".join(verdict["reasons"]))
        inputs = manifest.get("inputs", {})
        if not isinstance(inputs, dict) or any(
                not isinstance(refs, (list, tuple)) or
                any(not isinstance(ref, str) or not ref for ref in refs) for refs in inputs.values()):
            raise OrchestrationError("context_rejected", "inputs must contain reference lists")
        # A resolver must return a version-bound record from the caller's source index.
        # Without one, reference existence remains unknown.
        if resolve_ref is not None:
            for refs in inputs.values():
                for ref in refs:
                    try:
                        record = resolve_ref(ref)
                    except KeyError:
                        record = None
                    if (not isinstance(record, dict) or record.get("id") != ref
                            or record.get("inputDigest") != task.inputDigest):
                        raise OrchestrationError("context_rejected", "missing or stale reference: " + ref)
        return dict(taskId=task.id, role=task.role, targetKey=task.targetKey,
                    inputDigest=task.inputDigest, inputs={k: list(v) for k, v in inputs.items()},
                    referenceStatus="resolved" if resolve_ref is not None else "unknown")

    def prepare_provider_context(self, task_id, manifest, *, resolve_ref, current_digest, capabilities=()):
        """Prepare a provider request only from current, resolved and version-pinned inputs.

        materialize_context also supports inspection without a source index. This
        stricter entry point is the boundary for any subsequent provider call.
        """
        task = self.engine.get(task_id)
        fields = ("snapshotId", "profileId", "modelVersion", "promptVersion")
        if (not callable(resolve_ref) or not isinstance(current_digest, str) or not current_digest.strip()
                or any(not isinstance(getattr(task, key), str) or not getattr(task, key).strip() for key in fields)):
            raise OrchestrationError("context_rejected", "provider provenance and resolver are required")
        cache = {}

        def resolve(ref):
            if ref not in cache:
                record = resolve_ref(ref)
                if (not isinstance(record, dict) or record.get("snapshotId") != task.snapshotId
                        or record.get("profileId") != task.profileId):
                    return None
                cache[ref] = record
            return cache[ref]

        context = self.materialize_context(task_id, manifest, capabilities=capabilities,
                                           resolve_ref=resolve, current_digest=current_digest)
        if task.role == "counter_reviewer":
            for kind, refs in context["inputs"].items():
                if any(cache[ref].get("kind") != kind or cache[ref].get("originRole") in
                       ("author", "linker", "planner", "integrator") for ref in refs):
                    raise OrchestrationError("context_rejected", "counter-review input is not independent")
        return dict(context, **{key: getattr(task, key) for key in fields})

    def dispatch(self, now):
        """Reserve before returning leases. An unknown priority direction stops dispatch."""
        self._time(now)
        self.expire(now)
        if self.config.priority_order not in ("high_first", "low_first"):
            return dict(status="unknown", reason="priority_order", leases=[])
        with self._lock, self.engine._lock:
            if self._paused:
                return dict(status="paused", leases=[], running=[t.id for t in self.engine._tasks.values()
                                                              if t.state == "running"])
            changed = True
            while changed:
                changed = False
                for task in list(self.engine._tasks.values()):
                    if task.state != "queued":
                        continue
                    failed = []
                    for dep in task.dependencies:
                        upstream = self.engine.get(dep.taskId)
                        if upstream.state in ("failed", "canceled", "stale") or (
                                upstream.state == "blocked" and not self.engine._satisfied(dep)):
                            failed.append(dep.taskId)
                    if failed:
                        self.engine._put(replace(task, state="blocked", reason="dependency_failed",
                                                 diagnostics=task.diagnostics + tuple(failed)),
                                         "dependency_blocked")
                        changed = True
            running = sum(t.state == "running" for t in self.engine._tasks.values())
            slots = max(0, self.config.workers - running)
            ready = [self.engine.get(k) for k in self.engine.ready() if self._not_before.get(k, 0) <= now]
            sign = -1 if self.config.priority_order == "high_first" else 1
            ready.sort(key=lambda t: (sign * t.priority, t.registered_at, t.id))
            leases, partial = [], []
            for t in ready:
                if len(leases) >= slots:
                    break
                if not self.budget.reserve(t.id, t.cost):
                    partial.append(t.id)
                    continue
                token = uuid.uuid4().hex
                try:
                    lease = self.engine.acquire(t.id, t.revision, token, now, now + self.config.timeout_s)
                except Exception:
                    self.budget.release(t.id)
                    raise
                leases.append(lease)
            aging = None if self.config.aging_after_s is None else [
                t.id for t in ready if now - t.registered_at >= self.config.aging_after_s]
            return dict(status="partial" if partial else "ready", leases=leases,
                        budgetBlocked=partial, agingCandidates=aging)

    def pause(self):
        """Stop new dispatch; existing workers retain their leases and may finish."""
        with self._lock, self.engine._lock:
            self._paused = True
            return dict(status="paused", running=[t.id for t in self.engine._tasks.values() if t.state == "running"],
                        runningStopped=False)

    def resume(self, current_digests, current_snapshots=None):
        """Resume only after checking the current input digest of every pending task."""
        with self._lock, self.engine._lock:
            if not isinstance(current_digests, dict):
                raise OrchestrationError("context_rejected", "current input digests are required")
            for task in self.engine._tasks.values():
                if task.state in ("queued", "running"):
                    if current_digests.get(task.id) != task.inputDigest:
                        raise OrchestrationError("context_rejected", "missing or changed input: " + task.id)
                    if task.snapshotId is not None and (not isinstance(current_snapshots, dict)
                            or current_snapshots.get(task.id) != task.snapshotId):
                        raise OrchestrationError("context_rejected", "missing or changed snapshot: " + task.id)
            self._paused = False

    def heartbeat(self, task_id, revision, token, now):
        """Renew a worker lease; callers must use the returned revision for subsequent calls."""
        self._time(now)
        with self._lock, self.engine._lock:
            task = self.engine.get(task_id)
            if task.state != "running" or task.leaseToken != token or now > task.leaseUntil:
                raise OrchestrationError("lease_rejected", task_id)
            until = now + self.config.timeout_s
            if until <= task.leaseUntil:
                raise OrchestrationError("invalid_lease", "heartbeat must extend the lease")
            return self.engine.renew_lease(task_id, revision, token, now, until)

    def finish(self, task_id, revision, token, now, outcome, *, actual_cost, outputs=(), diagnostics=()):
        self._time(now)
        with self._lock, self.engine._lock:
            held = self.budget._held.get(task_id)
            if held is None:
                raise OrchestrationError("lease_rejected", "no active reservation for this task")
            if type(actual_cost) is not int or not 0 <= actual_cost <= held:
                raise ValueError("cost must be within the active reservation")
            task = self.engine.get(task_id)
            retry = outcome in ("rate_limited", "malformed")
            delay = backoff_delay(task.attempts, self.config) if outcome == "rate_limited" else 0
            exhausted = task.attempts >= min(task.attemptPolicy["maxAttempts"], self.config.max_retries + 1)
            if outcome == "ok":
                status, reason = "proposed", None
            elif outcome == "insufficient_evidence":
                status, reason = "blocked", "needs_input"
                diagnostics = tuple(diagnostics) + ("needs_input",)
            elif retry and not exhausted and delay is None:
                status, reason = "blocked", "backoff_unknown"
                diagnostics = tuple(diagnostics) + ("backoff_unknown",)
            else:
                status, reason = "failed", "retry_limit" if retry and exhausted else outcome
            result = self.engine.commit(task_id, revision, token, now, status, outputRefs=outputs,
                                        diagnostics=diagnostics, reason=reason)
            self.budget.settle(task_id, actual_cost)
            if retry and not exhausted and delay is not None:
                result = self.engine.retry(task_id, result.revision)
                self._not_before[task_id] = now + delay
            return result

    def expire(self, now):
        self._time(now)
        with self._lock, self.engine._lock:
            self._reconcile_reservations()
            expired = self.engine.expire_leases(now)
            for task_id in expired:
                if task_id in self.budget._held:
                    # A lost worker's actual spend is unknown. Keep the reservation
                    # charged until a separate accounting reconciliation.
                    self.budget.settle(task_id, self.budget._held[task_id])
                task = self.engine.get(task_id)
                limit = min(task.attemptPolicy["maxAttempts"], self.config.max_retries + 1)
                if task.state == "queued" and task.attempts >= limit:
                    self.engine._put(replace(task, state="failed", reason="retry_limit",
                                             diagnostics=task.diagnostics + ("retry_exhausted",)),
                                     "retry_exhausted")
            return expired

    def _reconcile_reservations(self):
        # A canceled or stale worker may already have spent its reservation.
        # Charge the full amount until its actual spend can be reconciled.
        for task_id, amount in tuple(self.budget._held.items()):
            if self.engine.get(task_id).state != "running":
                self.budget.settle(task_id, amount)

    def cancel(self, task_id, revision, reason):
        with self._lock, self.engine._lock:
            task = self.engine.cancel(task_id, revision, reason)
            self._not_before.pop(task_id, None)
            self._reconcile_reservations()
            return task

    def mark_stale(self, task_id, revision, new_input_digest):
        with self._lock, self.engine._lock:
            task = self.engine.mark_stale(task_id, revision, new_input_digest)
            self._not_before.pop(task_id, None)
            self._reconcile_reservations()
            return task

    @staticmethod
    def _time(now):
        if type(now) not in (int, float) or not isfinite(now):
            raise ValueError("time must be finite")

    def checkpoint(self, artifacts, cursor):
        with self._lock, self.engine._lock:
            self._reconcile_reservations()
            return dict(tasks=[dict(asdict(t), reviewed_dependencies=sorted(t.reviewed_dependencies))
                               for t in self.engine._tasks.values()],
                        log=list(self.engine.attempt_log()), artifacts=dict(artifacts), cursor=cursor,
                        remaining=self.budget.remaining, held=dict(self.budget._held),
                        notBefore=dict(self._not_before), paused=self._paused, config=asdict(self.config))

    @classmethod
    def restore(cls, data):
        running = {r["id"]: r for r in data["tasks"] if r["state"] == "running"}
        held = data["held"]
        if (not isinstance(held, dict) or set(held) != set(running) or any(
                type(v) is not int or v < 0 or v != running[k]["cost"] for k, v in held.items())):
            raise ValueError("checkpoint reservations do not match running tasks")
        engine = Orchestrator.restore(dict(tasks=data["tasks"], attemptLog=data["log"]))
        budget = Budget(data["remaining"])
        # Lost workers may have spent their full reservation.
        budget._held = dict(held)
        for task_id in tuple(budget._held):
            budget.settle(task_id, budget._held[task_id])
        scheduler = cls(engine, budget, SchedulerConfig(**data["config"]))
        if type(data.get("paused", False)) is not bool:
            raise ValueError("invalid checkpoint pause state")
        scheduler._paused = data.get("paused", False)
        scheduler._not_before = dict(data["notBefore"])
        for task_id, when in scheduler._not_before.items():
            if task_id not in engine._tasks:
                raise ValueError("checkpoint contains unknown retry task")
            cls._time(when)
        for task_id in running:
            task = engine.get(task_id)
            limit = min(task.attemptPolicy["maxAttempts"], scheduler.config.max_retries + 1)
            if task.state == "queued" and task.attempts >= limit:
                engine._put(replace(task, state="failed", reason="retry_limit"), "retry_exhausted")
        return scheduler, dict(data["artifacts"]), data["cursor"]
