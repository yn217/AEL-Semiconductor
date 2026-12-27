"""Bounded scheduler for the orchestration state machine. Callers own provider I/O."""
from dataclasses import asdict, replace
from threading import RLock
import uuid

from agent_orchestration import (AgentTask, Budget, Dependency, Orchestrator, OrchestrationError,
                                 SchedulerConfig, backoff_delay)
from agent_orchestration_model import validate_context


class Scheduler:
    def __init__(self, orchestrator, budget, config):
        if not isinstance(config, SchedulerConfig) or config.workers < 1 or config.timeout_s < 1:
            raise ValueError("invalid scheduler configuration")
        self.engine, self.budget, self.config = orchestrator, budget, config
        self._lock = RLock()
        self._not_before = {}

    def materialize_context(self, task_id, manifest):
        """Validate the manifest before any caller sends references to a provider."""
        task = self.engine.get(task_id)
        verdict = validate_context(task, manifest)
        if verdict["status"] != "ok":
            raise OrchestrationError("context_rejected", ",".join(verdict["reasons"]))
        inputs = manifest.get("inputs", {})
        if not isinstance(inputs, dict) or any(
                not isinstance(refs, (list, tuple)) or
                any(not isinstance(ref, str) or not ref for ref in refs) for refs in inputs.values()):
            raise OrchestrationError("context_rejected", "inputs must contain reference lists")
        return dict(taskId=task.id, role=task.role, targetKey=task.targetKey,
                    inputDigest=task.inputDigest, inputs={k: list(v) for k, v in inputs.items()})

    def dispatch(self, now):
        """Reserve before returning leases. An unknown priority direction stops dispatch."""
        if self.config.priority_order not in ("high_first", "low_first"):
            return dict(status="unknown", reason="priority_order", leases=[])
        with self._lock, self.engine._lock:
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

    def finish(self, task_id, revision, token, now, outcome, *, actual_cost, outputs=(), diagnostics=()):
        with self._lock, self.engine._lock:
            held = self.budget._held.get(task_id)
            if held is None or type(actual_cost) is not int or not 0 <= actual_cost <= held:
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
        with self._lock, self.engine._lock:
            expired = self.engine.expire_leases(now)
            for task_id in expired:
                if task_id in self.budget._held:
                    # A lost worker's actual spend is unknown. Keep the reservation
                    # charged until a separate accounting reconciliation.
                    self.budget.settle(task_id, self.budget._held[task_id])
            return expired

    def checkpoint(self, artifacts, cursor):
        with self._lock, self.engine._lock:
            return dict(tasks=[dict(asdict(t), reviewed_dependencies=sorted(t.reviewed_dependencies))
                               for t in self.engine._tasks.values()],
                        log=list(self.engine.attempt_log()), artifacts=dict(artifacts), cursor=cursor,
                        remaining=self.budget.remaining, held=dict(self.budget._held),
                        notBefore=dict(self._not_before), config=asdict(self.config))

    @classmethod
    def restore(cls, data):
        engine = Orchestrator()
        for row in data["tasks"]:
            row = dict(row)
            row["dependencies"] = tuple(Dependency(**d) for d in row["dependencies"])
            row["reviewed_dependencies"] = frozenset(row["reviewed_dependencies"])
            row["outputRefs"] = tuple(row["outputRefs"])
            row["diagnostics"] = tuple(row["diagnostics"])
            task = AgentTask(**row)
            engine._tasks[task.id] = task
        engine._check_acyclic(engine._tasks)
        engine._log = list(data["log"])
        budget = Budget(data["remaining"])
        budget._held = dict(data["held"])
        scheduler = cls(engine, budget, SchedulerConfig(**data["config"]))
        scheduler._not_before = dict(data["notBefore"])
        # A restarted process cannot authenticate its old workers. Invalidate
        # their leases and account for their reserved cost before dispatch.
        for task in list(engine._tasks.values()):
            if task.state == "running":
                if task.id in budget._held:
                    budget.settle(task.id, budget._held[task.id])
                exhausted = task.attempts >= task.attemptPolicy["maxAttempts"]
                engine._put(replace(task, state="failed" if exhausted else "queued",
                                    leaseToken=None, leaseUntil=None, reason="restart"),
                            "lease_revoked_on_restart")
        return scheduler, dict(data["artifacts"]), data["cursor"]
