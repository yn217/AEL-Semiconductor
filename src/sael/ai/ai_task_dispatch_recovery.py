"""EXT-140 candidate journal for existing RTL route plans. Local SQLite, no provider ownership.

Dispatch is recorded before calling the existing executor. A crash after dispatch leaves an
uncertain request that requires an explicit retry decision. External calls can be repeated.
"""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
import uuid


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _digest(value):
    return sha256(_json(value).encode("ascii")).hexdigest()


def result_disposition(result):
    """A committed receipt is not necessarily a completed candidate search."""
    if not isinstance(result, dict):
        return "needs_review"
    if (result.get("status") != "proposed" or not result.get("proposals")
            or not isinstance(result.get("proposals"), list)
            or any(not isinstance(result.get(key), list) for key in ("unresolved", "unprocessedRanges", "diagnostics"))
            or result["unresolved"] or result["unprocessedRanges"] or result["diagnostics"]):
        return "needs_review"
    return "proposed"


def route_identity(task, plan, provider_versions):
    if (task.kind != "propose_rtl_links" or plan.task_id != task.task_id or plan.snapshot_id != task.snapshot_id
            or plan.task_digest != task.digest or not plan.assignments):
        raise ValueError("RTL task/plan identity mismatch")
    routes = []
    for a in plan.assignments:
        version = provider_versions.get(a.provider_id)
        if not isinstance(version, str) or not version.strip():
            raise ValueError("provider version is required: " + a.provider_id)
        routes.append(dict(providerId=a.provider_id, modelId=a.model_id, local=a.is_local,
                           inputDigest=a.input_digest, preambleDigest=a.preamble_digest, providerVersion=version))
    return dict(taskId=task.task_id, snapshotId=task.snapshot_id, profileId=task.profile_id,
                taskDigest=task.digest, planStatus=plan.status, routes=routes,
                unplannedRanges=[dict(artifactId=r.artifact_id, rangeId=r.range_id, digest=r.digest)
                                 for r in plan.unprocessed])


class RtlRecoveryJournal:
    """A candidate sidecar journal. Never overwrites project sources or approves returned candidates."""

    def __init__(self, path, task, plan, provider_versions):
        self.path = str(path)
        self.identity = route_identity(task, plan, provider_versions)
        self.task_id = task.task_id
        self.plan = plan
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS recovery_jobs (task_id TEXT PRIMARY KEY, identity TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS recovery_routes (
                    task_id TEXT NOT NULL, idx INTEGER NOT NULL, state TEXT NOT NULL, token TEXT,
                    result TEXT, result_digest TEXT, PRIMARY KEY(task_id,idx));
                CREATE TABLE IF NOT EXISTS recovery_events (
                    task_id TEXT NOT NULL, idx INTEGER NOT NULL, event TEXT NOT NULL, detail TEXT);
            """)
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT identity FROM recovery_jobs WHERE task_id=?", (self.task_id,)).fetchone()
            if row and row[0] != _json(self.identity):
                raise ValueError("stale RTL recovery identity")
            if not row:
                db.execute("INSERT INTO recovery_jobs VALUES (?,?)", (self.task_id, _json(self.identity)))
                db.executemany("INSERT INTO recovery_routes(task_id,idx,state) VALUES (?,?,'pending')",
                               ((self.task_id, i) for i in range(len(plan.assignments))))

    def _event(self, db, index, event, detail=None):
        db.execute("INSERT INTO recovery_events VALUES (?,?,?,?)", (self.task_id, index, event, detail))

    def progress(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT idx,state,result FROM recovery_routes WHERE task_id=? ORDER BY idx",
                              (self.task_id,)).fetchall()
        committed = {i: json.loads(result) for i, s, result in rows if s == "committed"}
        return dict(pending=[i for i, s, _ in rows if s == "pending"],
                    uncertain=[i for i, s, _ in rows if s == "dispatched"],
                    committed=committed,
                    needsReview=[i for i, result in committed.items() if result_disposition(result) != "proposed"],
                    unplannedRanges=list(self.identity["unplannedRanges"]))

    def claim(self, index):
        token = uuid.uuid4().hex
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("UPDATE recovery_routes SET state='dispatched',token=? "
                                 "WHERE task_id=? AND idx=? AND state='pending'",
                                 (token, self.task_id, index)).rowcount
            if changed != 1:
                raise ValueError("route is not pending")
            self._event(db, index, "dispatch_boundary", token)
        return token

    def commit(self, index, token, result):
        encoded, digest = _json(result), _digest(result)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state,token,result_digest FROM recovery_routes WHERE task_id=? AND idx=?",
                             (self.task_id, index)).fetchone()
            if row == ("committed", token, digest):
                return "duplicate_ack"
            if not row or row[:2] != ("dispatched", token):
                raise ValueError("stale token or conflicting result")
            db.execute("UPDATE recovery_routes SET state='committed',result=?,result_digest=? WHERE task_id=? AND idx=?",
                       (encoded, digest, self.task_id, index))
            self._event(db, index, "result_committed", digest)
        return "committed"

    def retry_uncertain(self, index, *, authorized=False, reason=""):
        if authorized is not True or not isinstance(reason, str) or not reason.strip():
            raise ValueError("explicit retry authorization and reason required")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("UPDATE recovery_routes SET state='pending',token=NULL WHERE task_id=? AND idx=? AND state='dispatched'",
                                 (self.task_id, index)).rowcount
            if changed != 1:
                raise ValueError("route is not uncertain")
            self._event(db, index, "retry_may_repeat_external_call", reason)

    def run_pending(self, model, task, adapters, read_range, *, provider_versions, ai_policy,
                    external_send_enabled=False, cancelled=lambda: False):
        from .task_router import execute_assignment
        from .ai_policy_gate import require_ai_policy
        if route_identity(task, self.plan, provider_versions) != self.identity:
            raise ValueError("stale RTL recovery identity")
        if getattr(model, "snapshot_id", None) != task.snapshot_id or getattr(model, "profile", None) != task.profile_id:
            raise ValueError("stale model snapshot/profile")
        for index in self.progress()["pending"]:
            if cancelled():
                break
            assignment = self.plan.assignments[index]
            adapter = adapters.get(assignment.provider_id)
            if (getattr(adapter, "provider_id", None), getattr(adapter, "model_id", None), getattr(adapter, "is_local", None)) != (
                    assignment.provider_id, assignment.model_id, assignment.is_local):
                raise ValueError("provider adapter does not match route")
            require_ai_policy(ai_policy, task, adapter, external_send_enabled)
            token = self.claim(index)
            result = execute_assignment(model, task, self.plan, assignment, read_range, adapter,
                                        external_send_enabled=external_send_enabled, ai_policy=ai_policy, cancelled=cancelled)
            self.commit(index, token, result)
        return self.progress()
