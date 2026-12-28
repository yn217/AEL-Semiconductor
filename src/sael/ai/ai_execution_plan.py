"""AI execution plan: Task/Attempt separation, fenced result commit, obligation aggregation (GUI-020).
In-memory and pure; no I/O, no model calls. Not a UI and not an adapter."""
from dataclasses import dataclass, replace

STATES = frozenset({"PLANNED", "READY", "QUEUED", "RUNNING", "WAIT_RESOURCE", "WAIT_MANUAL", "PAUSE_REQUESTED",
                    "PAUSED", "CANCEL_REQUESTED", "CANCELED", "VALIDATING", "RETRY_REQUIRED", "COMPLETED",
                    "BLOCKED", "STALE", "ERROR"})
DISPATCHABLE = frozenset({"PLANNED", "READY", "QUEUED", "RETRY_REQUIRED", "WAIT_RESOURCE"})
DEFAULT_MAX_ATTEMPTS = 3


class PlanError(ValueError):
    def __init__(self, code, message=""):
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class Task:
    id: str
    obligations: frozenset
    parent: str = None
    deps: tuple = ()
    pass_id: str = "A"
    tokens: int = 0
    state: str = "READY"
    reason: str = None


@dataclass(frozen=True)
class Attempt:
    id: str
    task_id: str
    adapter: str
    fence: int
    state: str = "RUNNING"          # RUNNING | FINISHED | REJECTED_STALE
    exit_status: int = None
    committed: bool = False
    diagnostics: dict = None


class ExecutionPlan:
    def __init__(self, snapshot_id, expected, token_limit=None, max_attempts=DEFAULT_MAX_ATTEMPTS):
        self.snapshot_id = snapshot_id
        self.expected = frozenset(expected)        # E: fixed denominator, never grows
        self.token_limit = token_limit
        self.max_attempts = max_attempts
        self.tasks, self.attempts = {}, {}
        self.valid, self.approved, self.excluded = {}, set(), set()   # valid: obligation -> attempt id
        self.quarantine = []
        self.paused_adapters = {}                  # adapter -> reason (e.g. quota)
        self._fence = {}
        self._paused_plan = False

    def add_task(self, task_id, obligations, parent=None, deps=(), pass_id="A", tokens=0):
        obligations = frozenset(obligations)
        if task_id in self.tasks:
            raise PlanError("duplicate_task", task_id)
        if not obligations or not obligations <= self.expected:
            raise PlanError("unexpected_obligation", ",".join(sorted(obligations - self.expected)))
        if self.token_limit is not None and tokens > self.token_limit:
            raise PlanError("token_budget_exceeded", "split the task")
        for d in deps:
            if d not in self.tasks or d == task_id:
                raise PlanError("unknown_dependency_or_cycle", d)
        self.tasks[task_id] = Task(task_id, obligations, parent, tuple(deps), pass_id, tokens)
        return self.tasks[task_id]

    def split(self, task_id, children):
        """children: {child_id: obligations}. Union must equal the parent set, with no overlap."""
        parent = self.tasks[task_id]
        sets = {k: frozenset(v) for k, v in children.items()}
        total = sum(len(s) for s in sets.values())
        union = frozenset().union(*sets.values()) if sets else frozenset()
        if union != parent.obligations or total != len(union):
            raise PlanError("split_mismatch", "missing, extra or overlapping obligations")
        for cid, s in sets.items():
            self.add_task(cid, s, parent=task_id, deps=parent.deps, pass_id=parent.pass_id)
        self._set(task_id, "BLOCKED", "split")
        return tuple(sets)

    def _set(self, task_id, state, reason=None):
        self.tasks[task_id] = replace(self.tasks[task_id], state=state, reason=reason)

    def running(self, task_id):
        return [a for a in self.attempts.values() if a.task_id == task_id and a.state == "RUNNING"]

    def start_attempt(self, task_id, adapter, explicit_switch=False):
        t = self.tasks[task_id]
        if self._paused_plan or t.state not in DISPATCHABLE:
            raise PlanError("not_dispatchable", t.state)
        if self.running(task_id):
            raise PlanError("double_dispatch", task_id)
        if any(self.tasks[d].state != "COMPLETED" for d in t.deps):
            raise PlanError("dependency_not_completed", task_id)
        if adapter in self.paused_adapters:
            self._set(task_id, "WAIT_RESOURCE", self.paused_adapters[adapter])
            raise PlanError("adapter_waiting", adapter)
        used = [a for a in self.attempts.values() if a.task_id == task_id]
        if len(used) >= self.max_attempts:
            self._set(task_id, "BLOCKED", "retry_limit")
            raise PlanError("retry_limit", "human decision required")
        if used and used[-1].adapter != adapter and not explicit_switch:
            raise PlanError("adapter_switch_needs_explicit_choice", adapter)
        fence = self._fence[task_id] = self._fence.get(task_id, 0) + 1
        att = Attempt(f"{task_id}#{fence}", task_id, adapter, fence)
        self.attempts[att.id] = att
        self._set(task_id, "RUNNING")
        return att

    def quota_wait(self, adapter, reason="quota"):
        self.paused_adapters[adapter] = reason

    def quota_resume(self, adapter):
        self.paused_adapters.pop(adapter, None)

    def finish_attempt(self, attempt_id, fence, exit_status, result=None):
        """result: {ids: [...], schema_ok, trailer_ok, snapshot}. exit 0 alone never completes a task."""
        att = self.attempts[attempt_id]
        task = self.tasks[att.task_id]
        if att.state != "RUNNING" or att.fence != fence or fence != self._fence[att.task_id]:
            # Reject the incoming result without changing the authoritative attempt.
            # A wrong fence must not revoke a legitimate worker's live lease.
            self.quarantine.append((attempt_id, "stale_lease"))
            return {"accepted": False, "reason": "stale_lease"}
        done = replace(att, state="FINISHED", exit_status=exit_status)
        res = result or {}
        if exit_status != 0 or not res.get("schema_ok") or not res.get("trailer_ok"):
            self.attempts[att.id] = done
            self.quarantine.append((attempt_id, "invalid_output"))
            self._set(task.id, "RETRY_REQUIRED", "invalid_output")
            return {"accepted": False, "reason": "invalid_output"}
        if res.get("snapshot") != self.snapshot_id:
            self.attempts[att.id] = done
            self.quarantine.append((attempt_id, "stale_snapshot"))
            self._set(task.id, "STALE", "snapshot_changed")
            return {"accepted": False, "reason": "stale_snapshot"}
        ids = list(res.get("ids") or ())
        seen, dup = set(), set()
        for i in ids:
            (dup if i in seen else seen).add(i)
        unexpected = seen - task.obligations
        good = (seen & task.obligations) - dup
        missing = task.obligations - seen
        for i in good:
            self.valid.setdefault(i, att.id)
        diag = {"valid": sorted(good), "missing": sorted(missing), "duplicate": sorted(dup),
                "unexpected": sorted(unexpected)}
        self.attempts[att.id] = replace(done, committed=True, diagnostics=diag)
        incomplete = missing or dup or unexpected
        self._set(task.id, "RETRY_REQUIRED" if incomplete else "COMPLETED",
                  "incomplete_result" if incomplete else None)
        return {"accepted": True, **diag}

    def remaining_for_retry(self, task_id):
        return self.tasks[task_id].obligations - set(self.valid)

    def request_pause(self, task_id=None):
        """New dispatch stops; a running task only gets PAUSE_REQUESTED (stop is adapter-dependent)."""
        if task_id is None:
            self._paused_plan = True
            return
        state = self.tasks[task_id].state
        if state == "RUNNING":
            self._set(task_id, "PAUSE_REQUESTED")
        elif state in DISPATCHABLE:
            self._set(task_id, "PAUSED")

    def request_cancel(self, task_id):
        self._set(task_id, "CANCEL_REQUESTED" if self.running(task_id) else "CANCELED")

    def confirm_cancel(self, task_id):
        if self.tasks[task_id].state != "CANCEL_REQUESTED":
            raise PlanError("cancel_not_requested", task_id)
        self._set(task_id, "CANCELED")

    def approve(self, ids):
        ids = set(ids)
        if not ids <= set(self.valid):
            raise PlanError("approve_unprocessed", ",".join(sorted(ids - set(self.valid))))
        self.approved |= ids

    def exclude(self, ids):
        ids = set(ids)
        if not ids <= self.expected:
            raise PlanError("unexpected_obligation")
        self.excluded |= ids

    def metrics(self):
        e, v = self.expected, set(self.valid)
        tasks = {}
        for t in self.tasks.values():
            tasks[t.state] = tasks.get(t.state, 0) + 1
        return {"expected": len(e), "valid": len(v), "approved": len(self.approved),
                "excluded": len(self.excluded), "unprocessed": len(e - v),
                "remaining": len(e - (self.approved | self.excluded)),
                "tasks": len(self.tasks), "attempts": len(self.attempts), "taskStates": tasks,
                "obligationRate": (len(v) / len(e)) if e else None}
