"""GUI-005 (#647): in-work state transitions as a testable model.

Pure library, not wired to the Core, API or viewer. It encodes the issue's section 2 (state model),
section 3 (TR02-09/14 must not regenerate the whole screen or move the user's selection) and section 6
(request/snapshot/target matching, idempotent CAS save, history push vs replace). It approves nothing.
"""
from dataclasses import dataclass, field

STATES = ("IDLE", "TARGET_SELECTED", "LOADING_EVIDENCE", "READY_TO_COMPARE", "DECISION_DRAFT",
          "VALIDATING", "COMMITTING", "COMMITTED", "PARTIAL_EVIDENCE", "BLOCKED", "CONFLICT",
          "STALE", "ERROR", "CANCELED")

TRANSITIONS = {
    "TR01": "work-switch", "TR02": "target-select", "TR03": "related-jump", "TR04": "detail-expand",
    "TR05": "dock-switch", "TR06": "compare-direction", "TR07": "decision-edit", "TR08": "save",
    "TR09": "next-target", "TR10": "history-back-forward", "TR11": "deep-link",
    "TR12": "revision-profile-change", "TR13": "suspend-resume", "TR14": "job-complete",
    "TR15": "error-recovery",
}
NO_FULL_REDRAW = frozenset(f"TR{n:02d}" for n in range(2, 10))
PUSH_HISTORY = frozenset({"TR01", "TR02", "TR03", "TR09", "TR12"})
REPLACE_HISTORY = frozenset({"TR04", "TR05", "TR06"})


def redraw_scope(tr):
    return "region" if tr in NO_FULL_REDRAW or tr == "TR14" else "view"


def history_action(tr):
    if tr in PUSH_HISTORY:
        return "push"
    return "replace" if tr in REPLACE_HISTORY else "none"


@dataclass
class Workbench:
    state: str = "IDLE"
    target: str = None
    snapshot: str = None
    focus: str = None
    draft: dict = None
    committed: dict = field(default_factory=dict)
    jobs: dict = field(default_factory=dict)
    version: int = 0
    _req: int = 0
    _pending: tuple = None
    _saved_keys: dict = field(default_factory=dict)
    _evidence_complete: bool = False
    retained_drafts: dict = field(default_factory=dict)

    def select(self, target, snapshot, focus=None, *, discard=False):
        """TR02: a new request supersedes older ones; the heading changes first and old evidence is not reused."""
        same = (target, snapshot) == (self.target, self.snapshot)
        if self.draft is not None and not same and not discard:
            return None
        self._req += 1
        self._pending = (self._req, snapshot, target)
        self._evidence_complete = False
        self.target, self.snapshot, self.state = target, snapshot, "LOADING_EVIDENCE"
        if focus is not None:
            self.focus = focus
        if not same or discard:
            self.draft = self.retained_drafts.pop((snapshot, target), None) if not discard else None
        return self._req

    def evidence_loaded(self, request_id, snapshot, target, complete=True):
        if self._pending != (request_id, snapshot, target) or self.state != "LOADING_EVIDENCE":
            return False
        self._pending = None
        self._evidence_complete = bool(complete)
        self.state = "READY_TO_COMPARE" if complete else "PARTIAL_EVIDENCE"
        return True

    def edit(self, **fields):
        if self.state not in ("READY_TO_COMPARE", "PARTIAL_EVIDENCE", "DECISION_DRAFT", "ERROR"):
            return False
        self.draft = {**(self.draft or {}), **fields}
        if self.state != "PARTIAL_EVIDENCE":
            self.state = "DECISION_DRAFT"
        return True

    def save(self, idempotency_key, base_version, decision):
        """TR08: idempotent and CAS-guarded. Approval on partial evidence is refused; the draft survives failure."""
        if not isinstance(idempotency_key, str) or not idempotency_key:
            return "INVALID_KEY"
        if idempotency_key in self._saved_keys:
            saved_target, saved_snapshot, saved_decision, saved_version, result = self._saved_keys[idempotency_key]
            return result if (saved_target, saved_snapshot, saved_decision, saved_version) == (
                self.target, self.snapshot, decision, base_version) and self.draft is None else "KEY_CONFLICT"
        if self.draft is None:
            return "NO_DRAFT"
        if self.state not in ("DECISION_DRAFT", "PARTIAL_EVIDENCE", "ERROR", "BLOCKED", "CONFLICT"):
            return "BLOCKED"
        if not self._evidence_complete and decision == "approve":
            self.state = "BLOCKED"
            return "BLOCKED"
        if base_version != self.version:
            self.state = "CONFLICT"
            return "CONFLICT"
        self.version += 1
        self.committed[self.target] = {**self.draft, "decision": decision}
        self.draft, self.state = None, "COMMITTED"
        self._saved_keys[idempotency_key] = (self.target, self.snapshot, decision, base_version, "COMMITTED")
        return "COMMITTED"

    def fail_save(self):
        self.state = "ERROR"

    def next_target(self, target, snapshot, unsaved="cancel"):
        """TR09: with a pending draft the caller must choose discard (or have saved); otherwise it is refused."""
        if self.draft is not None:
            if unsaved not in ("discard", "retain"):
                return None
            if unsaved == "retain":
                self.retained_drafts[(self.snapshot, self.target)] = dict(self.draft)
            self.draft = None
        elif self.state == "DECISION_DRAFT":
            return None
        return self.select(target, snapshot)

    def job_done(self, job_id, result_snapshot):
        """TR14: never changes target, state or focus; results for another snapshot are quarantined."""
        slot = "applied" if result_snapshot == self.snapshot else "quarantined"
        self.jobs[job_id] = slot
        return slot

    def revision_changed(self, new_snapshot):
        """TR12: no automatic re-approval; existing decisions become stale until re-confirmed."""
        self.state = "STALE"
        self.snapshot = new_snapshot
        self.committed = {t: {**d, "stale": True} for t, d in self.committed.items()}
