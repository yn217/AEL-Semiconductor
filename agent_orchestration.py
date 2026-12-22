"""Agent orchestration scheduler rules (docs/85 7.3). Pure decisions; no I/O, no model calls."""
from dataclasses import dataclass, field, replace
from typing import Optional

UNKNOWN = "unknown"
VALID_ARTIFACT_STATES = frozenset({"proposed", "needs_review", "reviewed"})
DEFAULT_WORKERS, DEFAULT_RETRIES, DEFAULT_TIMEOUT_S = 2, 3, 120
FORBIDDEN_CAPABILITIES = frozenset({"shell", "canonical_write", "external_exec"})


@dataclass(frozen=True)
class AgentTask:
    id: str
    priority: int
    registered_at: float
    state: str = "queued"
    dependencies: tuple = ()
    reviewed_dependencies: frozenset = frozenset()
    attempts: int = 0
    cost: int = 0
    reason: Optional[str] = None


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


def detect_cycle(tasks):
    """Return a task id on a dependency cycle (or unknown dependency), else None."""
    ids = {t.id for t in tasks}
    deps = {t.id: t.dependencies for t in tasks}
    for t in tasks:
        for d in t.dependencies:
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
    for d in task.dependencies:
        dep = by_id[d]
        need = VALID_ARTIFACT_STATES if d not in task.reviewed_dependencies else {"reviewed"}
        if dep.state == "failed" or (dep.state == "blocked" and dep.reason == "dependency_failed"):
            return "failed"
        if dep.state not in need:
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
        if amount < 0 or task_id in self._held:
            raise ValueError("invalid reservation")
        if amount > self.remaining:
            return False
        self.remaining -= amount
        self._held[task_id] = amount
        return True

    def settle(self, task_id, actual):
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
    return {"tasks": [vars(t) | {"dependencies": list(t.dependencies),
                                 "reviewed_dependencies": sorted(t.reviewed_dependencies)}
                      for t in tasks],
            "artifacts": dict(artifacts), "cursor": cursor}


def resume(snap):
    """Restore tasks; running tasks return to queued (lease lost); nothing is dropped."""
    tasks = []
    for d in snap["tasks"]:
        d = dict(d, dependencies=tuple(d["dependencies"]),
                 reviewed_dependencies=frozenset(d["reviewed_dependencies"]))
        if d["state"] == "running":
            d["state"] = "queued"
        tasks.append(AgentTask(**d))
    return tasks, dict(snap["artifacts"]), snap["cursor"]


def authorize_model_request(capabilities):
    """Models get no shell or canonical-write capability."""
    denied = sorted(set(capabilities) & FORBIDDEN_CAPABILITIES)
    return (False, denied) if denied else (True, [])
