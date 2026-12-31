"""Durable run ledger: task states, leases, checkpoints, idempotent result commit, recovery (SEC-011 candidate)."""
import json
import math
import os
import sqlite3
import tempfile
import time
from collections import deque
from hashlib import sha256
from pathlib import Path


def _file_digest(path):
    digest = sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

TASK_TRANSITIONS = {
    "PLANNED": {"READY", "CANCELLED", "STALE", "SUPERSEDED"},
    "READY": {"LEASED", "PAUSED", "BLOCKED", "CANCELLED", "STALE", "SUPERSEDED"},
    "LEASED": {"RUNNING", "READY", "PAUSE_REQUESTED", "CANCEL_REQUESTED", "CANCELLED", "STALE"},
    "RUNNING": {"PARTIAL", "COMPLETE", "READY", "PAUSE_REQUESTED", "CANCEL_REQUESTED", "RETRY_WAIT", "FAILED",
                "BLOCKED", "CANCELLED", "STALE"},
    "PAUSE_REQUESTED": {"PAUSED", "PARTIAL", "COMPLETE", "READY", "CANCEL_REQUESTED", "CANCELLED", "STALE"},
    "CANCEL_REQUESTED": {"CANCELLED"},
    "PAUSED": {"READY", "CANCELLED", "STALE"},
    "PARTIAL": {"READY", "PAUSED", "CANCELLED", "STALE", "BLOCKED"},
    "RETRY_WAIT": {"READY", "FAILED", "CANCELLED", "STALE"},
    "BLOCKED": {"READY", "CANCELLED", "STALE"},
    "FAILED": {"READY", "CANCELLED"},
    "COMPLETE": {"BLOCKED", "STALE", "SUPERSEDED"},
    "CANCELLED": set(), "STALE": {"SUPERSEDED"}, "SUPERSEDED": set(),
}
ATTEMPT_TRANSITIONS = {
    "CREATED": {"RUNNING", "EXPIRED", "INTERRUPTED", "REJECTED"},
    "RUNNING": {"RESULT_STAGED", "COMMITTED", "INTERRUPTED", "EXPIRED", "REJECTED"},
    "RESULT_STAGED": {"COMMITTED", "INTERRUPTED", "EXPIRED", "REJECTED"},
    "COMMITTED": set(), "INTERRUPTED": set(), "EXPIRED": set(), "REJECTED": set(),
}
LIVE_TASK = ("LEASED", "RUNNING", "PAUSE_REQUESTED")
LIVE_ATTEMPT = ("CREATED", "RUNNING", "RESULT_STAGED")

SCHEMA = """
CREATE TABLE IF NOT EXISTS plans(plan_id TEXT PRIMARY KEY, digest TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(task_id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, state TEXT NOT NULL,
  scope_digest TEXT NOT NULL, lease_gen INTEGER NOT NULL DEFAULT 0, attempt_id TEXT, worker TEXT,
  expires REAL, retries INTEGER NOT NULL DEFAULT 0, reason TEXT, retry_not_before REAL);
CREATE TABLE IF NOT EXISTS obligations(task_id TEXT NOT NULL, key TEXT NOT NULL, PRIMARY KEY(task_id,key));
CREATE TABLE IF NOT EXISTS attempts(attempt_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, worker TEXT NOT NULL,
  generation INTEGER NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS staging(attempt_id TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL,
  payload TEXT NOT NULL, PRIMARY KEY(attempt_id,key));
CREATE TABLE IF NOT EXISTS results(task_id TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL,
  attempt_id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(task_id,key));
CREATE TABLE IF NOT EXISTS conflicts(id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, key TEXT,
  attempt_id TEXT, digest TEXT, existing_digest TEXT);
CREATE TABLE IF NOT EXISTS checkpoints(checkpoint_id TEXT PRIMARY KEY, task_id TEXT NOT NULL,
  attempt_id TEXT NOT NULL, lease_gen INTEGER NOT NULL, sequence INTEGER NOT NULL, state TEXT NOT NULL,
  reason TEXT, committed_count INTEGER NOT NULL, remaining_count INTEGER NOT NULL, scope_digest TEXT NOT NULL,
  input_digest TEXT NOT NULL DEFAULT '', result_artifact_refs TEXT NOT NULL DEFAULT '[]',
  UNIQUE(task_id,sequence));
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, task_id TEXT, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS plan_context(plan_id TEXT PRIMARY KEY, project TEXT, snapshot TEXT, profile TEXT,
  budget_policy TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS task_inputs(task_id TEXT PRIMARY KEY, input_manifest TEXT NOT NULL, input_digest TEXT NOT NULL,
  source_version TEXT, viewpoint_version TEXT, contract_version TEXT);
CREATE TABLE IF NOT EXISTS task_deps(task_id TEXT NOT NULL, depends_on TEXT NOT NULL, PRIMARY KEY(task_id,depends_on));
CREATE TABLE IF NOT EXISTS task_priorities(task_id TEXT PRIMARY KEY, priority INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS task_policy(task_id TEXT PRIMARY KEY, max_retries INTEGER, wait_seconds REAL,
  shrink_policy TEXT, manual_intervention TEXT, manual_deadline_policy TEXT);
CREATE TABLE IF NOT EXISTS errors(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, task_id TEXT, attempt_id TEXT,
  kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS artifacts(task_id TEXT NOT NULL, key TEXT NOT NULL, artifact_ref TEXT NOT NULL,
  digest TEXT NOT NULL, PRIMARY KEY(task_id,key));
CREATE TABLE IF NOT EXISTS commit_receipts(attempt_id TEXT PRIMARY KEY, generation INTEGER NOT NULL,
  staged_digests TEXT NOT NULL, summary TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS tasks_state_id ON tasks(state,task_id);
CREATE INDEX IF NOT EXISTS tasks_plan_state ON tasks(plan_id,state,task_id);
CREATE INDEX IF NOT EXISTS tasks_expiry ON tasks(state,expires);
CREATE INDEX IF NOT EXISTS attempts_task_generation ON attempts(task_id,generation);
CREATE INDEX IF NOT EXISTS deps_parent ON task_deps(depends_on,task_id);
CREATE INDEX IF NOT EXISTS events_task_sequence ON events(task_id,seq);
CREATE INDEX IF NOT EXISTS errors_task ON errors(task_id,id);
"""

REQUIRED_TABLES = ("plans", "tasks", "obligations", "attempts", "staging", "results", "conflicts", "checkpoints",
                   "events", "plan_context", "task_inputs", "task_deps", "task_policy", "errors", "artifacts",
                   "commit_receipts")


class LedgerError(Exception):
    pass


def _check_time(now):
    try:
        if type(now) not in (int, float) or not math.isfinite(now):
            raise ValueError
    except (ValueError, OverflowError):
        raise LedgerError("lease time must be finite") from None
    return now


def digest_of(payload):
    return sha256(payload.encode("utf-8")).hexdigest()


def _lease_deadline(now, ttl):
    try:
        if (isinstance(now, bool) or isinstance(ttl, bool)
                or not isinstance(now, (int, float)) or not isinstance(ttl, (int, float))
                or not math.isfinite(now) or not math.isfinite(ttl) or ttl <= 0):
            raise ValueError
        deadline = now + ttl
        if not math.isfinite(deadline) or deadline <= now:
            raise ValueError
        return deadline
    except (ValueError, OverflowError):
        raise LedgerError("lease time must be finite and ttl must advance the deadline") from None


class RunLedger:
    def __init__(self, path, artifact_dir=None):
        self.artifact_dir = Path(artifact_dir) if artifact_dir else None
        self.timings = {"checkpoint": []}
        self.db = sqlite3.connect(str(path), isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self._migrate()
        self.fault = None  # test hook: callable(point) may raise to simulate a crash

    def _migrate(self):
        def cols(t):
            return {r[1] for r in self.db.execute(f"PRAGMA table_info({t})")}
        for col, ddl in (("input_digest", "TEXT NOT NULL DEFAULT ''"),
                         ("result_artifact_refs", "TEXT NOT NULL DEFAULT '[]'")):
            if col not in cols("checkpoints"):
                self.db.execute(f"ALTER TABLE checkpoints ADD COLUMN {col} {ddl}")
        if "retry_not_before" not in cols("tasks"):
            self.db.execute("ALTER TABLE tasks ADD COLUMN retry_not_before REAL")
        for col in ("created_at", "started_at", "heartbeat_at", "ended_at"):
            if col not in cols("attempts"):
                self.db.execute(f"ALTER TABLE attempts ADD COLUMN {col} REAL")
        self._migrate_queue_totals()

    def _migrate_queue_totals(self):
        """Materialize exact assignment counts once; triggers keep them transactionally current."""
        exists = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='queue_totals'"
        if self.db.execute(exists).fetchone():
            return
        with self._tx():
            if self.db.execute(exists).fetchone():
                return
            self.db.execute("CREATE TABLE queue_totals(id INTEGER PRIMARY KEY CHECK(id=1), "
                            "expected INTEGER NOT NULL, committed INTEGER NOT NULL)")
            self.db.execute("INSERT INTO queue_totals SELECT 1,(SELECT COUNT(*) FROM obligations),"
                            "(SELECT COUNT(*) FROM obligations o JOIN results r ON r.task_id=o.task_id AND r.key=o.key)")
            def match(table, ref):
                return f"EXISTS(SELECT 1 FROM {table} WHERE task_id={ref}.task_id AND key={ref}.key)"
            for table, other in (("obligations", "results"), ("results", "obligations")):
                expected = "+1" if table == "obligations" else "+0"
                for event, ref, sign in (("INSERT", "NEW", "+"), ("DELETE", "OLD", "-")):
                    delta = expected if sign == "+" else expected.replace("+", "-")
                    self.db.execute(f"CREATE TRIGGER queue_{table}_{event} AFTER {event} ON {table} BEGIN "
                        f"UPDATE queue_totals SET expected=expected{delta}, "
                        f"committed=committed{sign}{match(other, ref)} WHERE id=1; END")
                self.db.execute(f"CREATE TRIGGER queue_{table}_UPDATE AFTER UPDATE OF task_id,key ON {table} BEGIN "
                    f"UPDATE queue_totals SET committed=committed-{match(other, 'OLD')}+{match(other, 'NEW')} "
                    "WHERE id=1; END")

    def queue_totals(self):
        """Read exact counts, including for older read-only ledgers without the cache."""
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='queue_totals'").fetchone():
            row = self.db.execute("SELECT expected,committed FROM queue_totals WHERE id=1").fetchone()
            return row[0], row[1]
        row = self.db.execute("SELECT (SELECT COUNT(*) FROM obligations), (SELECT COUNT(*) FROM obligations o "
                              "JOIN results r ON r.task_id=o.task_id AND r.key=o.key)").fetchone()
        return row[0], row[1]

    def close(self):
        self.db.close()

    @classmethod
    def open_readonly(cls, path):
        """Open an existing ledger for previews without creating or migrating it."""
        ledger = cls.__new__(cls)
        ledger.artifact_dir = None
        ledger.db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        ledger.db.row_factory = sqlite3.Row
        return ledger

    def _hit(self, point):
        if self.fault:
            self.fault(point)

    def _tx(self):
        return _Tx(self.db)

    def _event(self, task_id, kind, detail, now=None):
        self.db.execute("INSERT INTO events(ts,task_id,kind,detail) VALUES(?,?,?,?)",
                        (time.time() if now is None else now, task_id, kind, json.dumps(detail, sort_keys=True)))

    def _set_task(self, task_id, new, reason=None, now=None, **cols):
        row = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise LedgerError(f"unknown task {task_id}")
        if new not in TASK_TRANSITIONS[row["state"]]:
            raise LedgerError(f"illegal task transition {row['state']} -> {new}")
        sets = ["state=?", "reason=?"] + [f"{c}=?" for c in cols]
        self.db.execute(f"UPDATE tasks SET {','.join(sets)} WHERE task_id=?",
                        (new, reason, *cols.values(), task_id))
        self._event(task_id, "TASK_STATE", {"from": row["state"], "to": new, "reason": reason}, now)

    def _set_attempt(self, attempt_id, new, now=None):
        row = self.db.execute("SELECT state FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
        if new not in ATTEMPT_TRANSITIONS[row["state"]]:
            raise LedgerError(f"illegal attempt transition {row['state']} -> {new}")
        self.db.execute("UPDATE attempts SET state=? WHERE attempt_id=?", (new, attempt_id))
        if now is not None:
            _check_time(now)
            if new == "RUNNING":
                self.db.execute("UPDATE attempts SET started_at=? WHERE attempt_id=?", (now, attempt_id))
            elif new in ("COMMITTED", "INTERRUPTED", "EXPIRED", "REJECTED"):
                self.db.execute("UPDATE attempts SET ended_at=? WHERE attempt_id=?", (now, attempt_id))

    # ---- plan ----
    def create_plan(self, plan_id, plan_digest, tasks, context=None):
        """tasks: {task_id: {"scope_digest", "obligations": [keys], optional "input_manifest" (dict),
        "source_version", "viewpoint_version", "contract_version", "depends_on": [task_ids], "policy": {...}}}
        context: {"project", "snapshot", "profile", "budget_policy"}"""
        for tid, spec in tasks.items():
            if any(d not in tasks or d == tid for d in spec.get("depends_on", [])):
                raise LedgerError(f"{tid}: unknown or self dependency")
        # Validate the entire graph before writing any plan or task rows.
        indegree = {tid: len(set(spec.get("depends_on", ()))) for tid, spec in tasks.items()}
        children = {tid: [] for tid in tasks}
        for tid, spec in tasks.items():
            deps = spec.get("depends_on", ())
            if len(set(deps)) != len(deps):
                raise LedgerError(f"{tid}: duplicate dependency")
            for dep in deps:
                children[dep].append(tid)
        ready = deque(tid for tid, degree in indegree.items() if degree == 0)
        visited = 0
        while ready:
            parent = ready.popleft()
            visited += 1
            for child in children[parent]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    ready.append(child)
        if visited != len(tasks):
            blocked = [tid for tid, degree in indegree.items() if degree][:10]
            raise LedgerError(f"dependency cycle blocks tasks: {', '.join(blocked)}")
        with self._tx():
            self.db.execute("INSERT INTO plans VALUES(?,?,'ACTIVE')", (plan_id, plan_digest))
            ctx = context or {}
            self.db.execute("INSERT INTO plan_context VALUES(?,?,?,?,?)",
                            (plan_id, ctx.get("project"), ctx.get("snapshot"), ctx.get("profile"),
                             json.dumps(ctx.get("budget_policy", {}), sort_keys=True)))
            for tid, spec in tasks.items():
                keys = list(spec["obligations"])
                if len(set(keys)) != len(keys) or not keys:
                    raise LedgerError(f"{tid}: obligations must be unique and non-empty")
                self.db.execute("INSERT INTO tasks(task_id,plan_id,state,scope_digest) VALUES(?,?,'PLANNED',?)",
                                (tid, plan_id, spec["scope_digest"]))
                self.db.executemany("INSERT INTO obligations VALUES(?,?)", [(tid, k) for k in keys])
                if "input_manifest" in spec:
                    man = json.dumps(spec["input_manifest"], sort_keys=True)
                    self.db.execute("INSERT INTO task_inputs VALUES(?,?,?,?,?,?)",
                                    (tid, man, digest_of(man), spec.get("source_version"),
                                     spec.get("viewpoint_version"), spec.get("contract_version")))
                for dep in spec.get("depends_on", []):
                    self.db.execute("INSERT INTO task_deps VALUES(?,?)", (tid, dep))
                if spec.get("policy"):
                    self._store_policy(tid, spec["policy"])
                self._set_task(tid, "READY", "PLAN_CREATED")
                if spec.get("blocked_reason"):
                    self._set_task(tid, "BLOCKED", spec["blocked_reason"])

    def _store_policy(self, tid, pol):
        self.db.execute("INSERT OR REPLACE INTO task_policy VALUES(?,?,?,?,?,?)",
                        (tid, pol.get("max_retries"), pol.get("wait_seconds"),
                         json.dumps(pol.get("shrink_policy"), sort_keys=True),
                         json.dumps(pol.get("manual_intervention"), sort_keys=True),
                         json.dumps(pol.get("manual_deadline_policy"), sort_keys=True)))

    def set_task_policy(self, task_id, **policy):
        """Store retry/wait/shrink/manual policies as given; the ledger does not invent values."""
        with self._tx():
            self._store_policy(task_id, policy)

    def get_task_policy(self, task_id):
        r = self.db.execute("SELECT * FROM task_policy WHERE task_id=?", (task_id,)).fetchone()
        if r is None:
            return None
        return {"max_retries": r["max_retries"], "wait_seconds": r["wait_seconds"],
                "shrink_policy": json.loads(r["shrink_policy"]),
                "manual_intervention": json.loads(r["manual_intervention"]),
                "manual_deadline_policy": json.loads(r["manual_deadline_policy"])}

    # ---- lease ----
    def priority_preview(self, task_id, priority):
        """Preview dispatch order for the selected plan without interrupting workers."""
        if type(priority) is not int or not -1000 <= priority <= 1000:
            raise LedgerError("priority must be an integer between -1000 and 1000")
        task = self.db.execute("SELECT plan_id,state FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if not task or task["state"] != "READY":
            raise LedgerError("only ready tasks can be reprioritized")
        rows = self.db.execute("""SELECT t.task_id,coalesce(p.priority,0) priority
            FROM tasks t LEFT JOIN task_priorities p USING(task_id)
            WHERE t.plan_id=? AND t.state='READY' AND NOT EXISTS (
              SELECT 1 FROM task_deps d JOIN tasks u ON u.task_id=d.depends_on
              WHERE d.task_id=t.task_id AND u.state!='COMPLETE')
            ORDER BY priority,t.task_id""", (task["plan_id"],)).fetchall()
        before = [(r["task_id"], r["priority"]) for r in rows]
        if task_id not in {tid for tid, _ in before}:
            raise LedgerError("task dependencies are not complete")
        after = sorted(((tid, priority if tid == task_id else p) for tid, p in before),
                       key=lambda item: (item[1], item[0]))
        token = digest_of(json.dumps([task["plan_id"], task_id, priority, before], separators=(",", ":")))
        return dict(task=task_id, priority=priority, before=before, after=after, digest=token,
                    oldPosition=next(i + 1 for i, (tid, _) in enumerate(before) if tid == task_id),
                    newPosition=next(i + 1 for i, (tid, _) in enumerate(after) if tid == task_id))

    def set_priority(self, task_id, priority, expected_digest, actor, reason, now=0.0):
        with self._tx():
            preview = self.priority_preview(task_id, priority)
            if preview["digest"] != expected_digest:
                raise LedgerError("queue changed; preview priority again")
            self.db.execute("INSERT OR REPLACE INTO task_priorities VALUES(?,?)", (task_id, priority))
            self._event(task_id, "PRIORITY_CHANGED", dict(priority=priority, actor=actor, reason=reason), now)

    def lease(self, worker, now, ttl, task_id=None):
        """Atomically lease one READY task with all dependencies COMPLETE; returns (task_id, attempt_id, generation) or None."""
        deadline = _lease_deadline(now, ttl)
        with self._tx():
            row = self.db.execute("""SELECT t.task_id, t.lease_gen FROM tasks t JOIN plans p USING(plan_id)
                LEFT JOIN task_priorities priority ON priority.task_id=t.task_id
                WHERE t.state='READY' AND p.state='ACTIVE' AND (? IS NULL OR t.task_id=?) AND NOT EXISTS (
                  SELECT 1 FROM task_deps d JOIN tasks u ON u.task_id=d.depends_on
                  WHERE d.task_id=t.task_id AND u.state!='COMPLETE')
                ORDER BY coalesce(priority.priority,0),t.task_id LIMIT 1""", (task_id, task_id)).fetchone()
            if row is None:
                return None
            gen = row["lease_gen"] + 1
            attempt = f"{row['task_id']}-ATT-{gen}"
            self.db.execute("INSERT INTO attempts(attempt_id,task_id,worker,generation,state,created_at) "
                            "VALUES(?,?,?,?,'CREATED',?)", (attempt, row["task_id"], worker, gen, now))
            self._set_task(row["task_id"], "LEASED", "LEASE", now, lease_gen=gen, attempt_id=attempt,
                           worker=worker, expires=deadline)
            self._hit("lease_before_commit")
        self._hit("lease_after_commit")
        return row["task_id"], attempt, gen

    def start(self, attempt_id, generation, now=None):
        with self._tx():
            self._require_current(attempt_id, generation)
            self._set_attempt(attempt_id, "RUNNING", now)
            tid = self._attempt_task(attempt_id)
            self._set_task(tid, "RUNNING", "START")

    def heartbeat(self, attempt_id, generation, now, ttl):
        deadline = _lease_deadline(now, ttl)
        with self._tx():
            self._require_current(attempt_id, generation, now)
            self.db.execute("UPDATE tasks SET expires=max(expires, ?) WHERE attempt_id=?", (deadline, attempt_id))
            self.db.execute("UPDATE attempts SET heartbeat_at=CASE WHEN heartbeat_at IS NULL THEN ? "
                            "ELSE max(heartbeat_at, ?) END WHERE attempt_id=?", (now, now, attempt_id))

    def _attempt_task(self, attempt_id):
        return self.db.execute("SELECT task_id FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()[0]

    def _require_current(self, attempt_id, generation, now=None):
        if now is not None:
            _check_time(now)
        r = self.db.execute("""SELECT a.state a_state, a.generation, t.attempt_id cur, t.lease_gen, t.state t_state,
            t.expires
            FROM attempts a JOIN tasks t USING(task_id) WHERE a.attempt_id=?""", (attempt_id,)).fetchone()
        if r is None:
            raise LedgerError("unknown attempt")
        if (r["cur"] != attempt_id or r["generation"] != generation or r["lease_gen"] != generation
                or r["a_state"] not in LIVE_ATTEMPT or r["t_state"] not in LIVE_TASK
                or (now is not None and (r["expires"] is None or r["expires"] <= now))):
            raise LedgerError("stale lease generation")

    def expire_leases(self, now, force=False, task_ids=None):
        """Expire overdue leases (all live ones when force, e.g. on restart). Expiry is not proof the worker stopped."""
        _check_time(now)
        out = []
        if task_ids is not None and not task_ids:
            return out
        scope = "" if task_ids is None else " AND task_id IN (%s)" % ",".join("?" for _ in task_ids)
        with self._tx():
            for r in self.db.execute("SELECT task_id, attempt_id FROM tasks WHERE state IN (?,?,?) AND (?=1 OR expires<=?)" + scope,
                                     (*LIVE_TASK, 1 if force else 0, now, *(task_ids or ()))).fetchall():
                self._set_attempt(r["attempt_id"], "EXPIRED", now)
                self._set_task(r["task_id"], "READY", "LEASE_EXPIRED", now, expires=None, worker=None)
                self._checkpoint(r["task_id"], r["attempt_id"], "READY", "LEASE_EXPIRED")
                out.append(r["task_id"])
        return out

    # ---- results ----
    def stage_result(self, attempt_id, results):
        """Store unverified output in staging; never counts as done."""
        replay_error = False
        with self._tx():
            attempt = self.db.execute("SELECT state, task_id FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
            if attempt is None:
                raise LedgerError("unknown attempt")
            if attempt["state"] == "COMMITTED":
                receipt = self.db.execute("SELECT staged_digests FROM commit_receipts WHERE attempt_id=?",
                                          (attempt_id,)).fetchone()
                incoming = {k: digest_of(v) for k, v in results.items()}
                saved = json.loads(receipt[0]) if receipt else None
                if saved != incoming:
                    replay_error = True
                    self._event(attempt["task_id"], "COMMITTED_REPLAY_CONFLICT", {"attempt": attempt_id})
                    for key, dg in incoming.items():
                        if saved is None or saved.get(key) != dg:
                            self.db.execute("INSERT INTO conflicts(task_id,key,attempt_id,digest,existing_digest) "
                                            "VALUES(?,?,?,?,?)",
                                            (attempt["task_id"], key, attempt_id, dg, (saved or {}).get(key, "")))
            else:
                for k, payload in results.items():
                    self.db.execute("INSERT OR REPLACE INTO staging VALUES(?,?,?,?)",
                                    (attempt_id, k, digest_of(payload), payload))
                if attempt["state"] == "RUNNING":
                    self._set_attempt(attempt_id, "RESULT_STAGED")
        if replay_error:
            raise LedgerError("committed result replay differs")
        self._hit("after_stage")

    def put_artifact(self, payload):
        """Immutable content-addressed artifact written before the DB reference is committed."""
        if self.artifact_dir is None:
            return None
        d = digest_of(payload)
        self.artifact_dir.mkdir(parents=True, exist_ok=True)
        final = self.artifact_dir / f"{d}.json"
        if final.exists():
            if _file_digest(final) != d:
                raise LedgerError("existing artifact digest mismatch")
        else:
            self._hit("artifact_write")
            fd, name = tempfile.mkstemp(prefix=d + ".", suffix=".tmp", dir=self.artifact_dir)
            tmp = Path(name)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(payload.encode("utf-8"))
                    stream.flush()
                    os.fsync(stream.fileno())
                try:
                    os.link(tmp, final)
                except FileExistsError:
                    if _file_digest(final) != d:
                        raise LedgerError("existing artifact digest mismatch")
            finally:
                tmp.unlink(missing_ok=True)
        return f"sha256:{d}"

    @staticmethod
    def _validate(key, payload, schema, require_evidence, evidence_check):
        if schema is None and not require_evidence:
            return None
        try:
            obj = json.loads(payload)
        except ValueError:
            return "schema: payload is not JSON"
        if not isinstance(obj, dict):
            return "schema: payload is not an object"
        for f in (schema or {}).get("required", []):
            if f not in obj:
                return f"schema: missing {f}"
        if require_evidence:
            ev = obj.get("evidence")
            if not isinstance(ev, list) or not ev:
                return "evidence: missing"
            if evidence_check is not None and not evidence_check(key, ev):
                return "evidence: check failed"
        return None

    def _check_inputs(self, tid, manifest_digest, versions):
        r = self.db.execute("SELECT * FROM task_inputs WHERE task_id=?", (tid,)).fetchone()
        if r is None:
            if manifest_digest is not None or versions:
                raise LedgerError("input mismatch: no stored input manifest")
            return
        if manifest_digest is not None and manifest_digest != r["input_digest"]:
            raise LedgerError("input mismatch: manifest digest")
        for k in ("source_version", "viewpoint_version", "contract_version"):
            if versions and k in versions and versions[k] != r[k]:
                raise LedgerError(f"input mismatch: {k}")

    def _receipt(self, attempt_id, generation, manifest_digest, versions):
        row = self.db.execute("""SELECT r.*, a.task_id, a.state, t.attempt_id current_attempt, t.lease_gen
            FROM commit_receipts r JOIN attempts a USING(attempt_id)
            JOIN tasks t ON t.task_id=a.task_id WHERE r.attempt_id=?""", (attempt_id,)).fetchone()
        if row is None:
            return None
        if (row["generation"] != generation or row["state"] != "COMMITTED"
                or row["current_attempt"] != attempt_id or row["lease_gen"] != generation):
            raise LedgerError("stale lease generation")
        self._check_inputs(row["task_id"], manifest_digest, versions)
        return json.loads(row["summary"])

    def commit_result(self, attempt_id, generation, now=0.0, valid_keys=None, manifest_digest=None,
                      versions=None, schema=None, require_evidence=False, evidence_check=None):
        """Commit staged results atomically. Idempotent per (task,key,digest); differing digests are conflicts.
        manifest_digest/versions (source/viewpoint/contract) must match the stored task inputs; schema is
        {"required": [fields]}; require_evidence needs a non-empty "evidence" list (optionally evidence_check)."""
        _check_time(now)
        summary = {"committed": [], "duplicate": [], "conflict": [], "rejected": [], "reasons": {}}
        refs = {}
        try:
            with self._tx():
                receipt = self._receipt(attempt_id, generation, manifest_digest, versions)
                if receipt is not None:
                    return receipt
            if self.artifact_dir is not None:
                for s_ in self.db.execute("SELECT key,payload FROM staging WHERE attempt_id=?", (attempt_id,)).fetchall():
                    refs[s_["key"]] = self.put_artifact(s_["payload"])
            with self._tx():
                receipt = self._receipt(attempt_id, generation, manifest_digest, versions)
                if receipt is not None:
                    return receipt
                self._require_current(attempt_id, generation, now)
                tid = self._attempt_task(attempt_id)
                self._check_inputs(tid, manifest_digest, versions)
                allowed = {r[0] for r in self.db.execute("SELECT key FROM obligations WHERE task_id=?", (tid,))}
                staged = self.db.execute("SELECT key,digest,payload FROM staging WHERE attempt_id=?", (attempt_id,)).fetchall()
                staged_digests = {s["key"]: s["digest"] for s in staged}
                self._hit("before_commit")
                for s in staged:
                    if s["key"] not in allowed:
                        why = "obligation: not expected"
                    elif digest_of(s["payload"]) != s["digest"]:
                        why = "digest: mismatch"
                    elif valid_keys is not None and s["key"] not in valid_keys:
                        why = "obligation: not in valid keys"
                    else:
                        why = self._validate(s["key"], s["payload"], schema, require_evidence, evidence_check)
                    if why:
                        summary["rejected"].append(s["key"])
                        summary["reasons"][s["key"]] = why
                        continue
                    old = self.db.execute("SELECT digest FROM results WHERE task_id=? AND key=?", (tid, s["key"])).fetchone()
                    if old is None:
                        self.db.execute("INSERT INTO results VALUES(?,?,?,?,?)",
                                        (tid, s["key"], s["digest"], attempt_id, s["payload"]))
                        if refs.get(s["key"]):
                            self.db.execute("INSERT INTO artifacts VALUES(?,?,?,?)",
                                            (tid, s["key"], refs[s["key"]], s["digest"]))
                        summary["committed"].append(s["key"])
                    elif old["digest"] == s["digest"]:
                        summary["duplicate"].append(s["key"])
                    else:
                        self.db.execute("INSERT INTO conflicts(task_id,key,attempt_id,digest,existing_digest) VALUES(?,?,?,?,?)",
                                        (tid, s["key"], attempt_id, s["digest"], old["digest"]))
                        summary["conflict"].append(s["key"])
                self._hit("after_results")
                self.db.execute("DELETE FROM staging WHERE attempt_id=? AND key IN (SELECT key FROM results WHERE task_id=?)",
                                (attempt_id, tid))
                self._set_attempt(attempt_id, "COMMITTED", now)
                has_remaining = self._has_remaining(tid)
                pause = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()[0] == "PAUSE_REQUESTED"
                new = "COMPLETE" if not has_remaining else ("PAUSED" if pause else "PARTIAL")
                self._set_task(tid, new, "RESULT_COMMITTED", now, expires=None, worker=None)
                self._checkpoint(tid, attempt_id, new, "RESULT_COMMITTED")
                self._event(tid, "COMMIT", {k: len(v) for k, v in summary.items()}, now)
                self.db.execute("INSERT INTO commit_receipts VALUES(?,?,?,?)",
                                (attempt_id, generation, json.dumps(staged_digests, sort_keys=True),
                                 json.dumps(summary, sort_keys=True)))
                self._hit("before_tx_end")
        except LedgerError as exc:
            if "stale lease" in str(exc):
                self._event(None, "STALE_RESULT_REJECTED", {"attempt": attempt_id, "generation": generation})
            elif "input mismatch" in str(exc):
                self._event(None, "INPUT_MISMATCH_REJECTED", {"attempt": attempt_id, "error": str(exc)})
            raise
        self._hit("after_commit")
        return summary

    def gc_orphan_artifacts(self, now, grace=0.0):
        """Delete artifact/tmp files no DB row references that are at least grace seconds old."""
        if self.artifact_dir is None or not self.artifact_dir.exists():
            return []
        used = {r[0] for r in self.db.execute("SELECT digest FROM artifacts")}
        out = []
        for f in sorted(self.artifact_dir.iterdir()):
            if f.suffix == ".json" and f.stem in used:
                continue
            if now - f.stat().st_mtime >= grace:
                f.unlink()
                out.append(f.name)
        return out

    def verify_artifacts(self, task_id):
        """Problems for committed results: DB reference missing, file missing, or digest corrupt."""
        probs = []
        if self.artifact_dir is None:
            return probs
        rows = {r["key"]: r for r in self.db.execute("SELECT * FROM artifacts WHERE task_id=?", (task_id,))}
        for r in self.db.execute("SELECT key FROM results WHERE task_id=?", (task_id,)):
            if r["key"] not in rows:
                probs.append(("ARTIFACT_REF_MISSING", r["key"]))
        for k, a in rows.items():
            f = self.artifact_dir / f"{a['digest']}.json"
            if not f.exists():
                probs.append(("ARTIFACT_MISSING", k))
            elif _file_digest(f) != a["digest"]:
                probs.append(("ARTIFACT_CORRUPT", k))
        return probs

    def remaining(self, task_id):
        return sorted(r[0] for r in self.db.execute(
            "SELECT key FROM obligations WHERE task_id=? AND key NOT IN (SELECT key FROM results WHERE task_id=?)",
            (task_id, task_id)))

    def plan_completion_preview(self, plan_id, offset=0, limit=50):
        """Assess processing coverage without treating committed output as human approval."""
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
            raise LedgerError("invalid completion page")
        plan = self.db.execute("SELECT digest,state FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
        if not plan:
            raise LedgerError("unknown plan")
        counts = self.db.execute("""SELECT COUNT(*),COUNT(r.key) FROM obligations o
            JOIN tasks t ON t.task_id=o.task_id LEFT JOIN results r ON r.task_id=o.task_id AND r.key=o.key
            WHERE t.plan_id=?""", (plan_id,)).fetchone()
        states = {r[0]: r[1] for r in self.db.execute(
            "SELECT state,COUNT(*) FROM tasks WHERE plan_id=? GROUP BY state", (plan_id,))}
        missing = self.db.execute("""SELECT o.task_id,o.key,t.state FROM obligations o
            JOIN tasks t ON t.task_id=o.task_id LEFT JOIN results r ON r.task_id=o.task_id AND r.key=o.key
            WHERE t.plan_id=? AND r.key IS NULL ORDER BY o.task_id,o.key LIMIT ? OFFSET ?""",
                                  (plan_id, limit, offset)).fetchall()
        remaining = counts[0] - counts[1]
        unresolved = sum(n for state, n in states.items() if state != "COMPLETE")
        return dict(planId=plan_id, digest=plan[0], state=plan[1], unit="TASK_OBLIGATION_ASSIGNMENT",
                    expected=counts[0], processed=counts[1], remaining=remaining, taskStates=states,
                    unresolvedTasks=unresolved, approved=None, excluded=None,
                    readyForReview=counts[0] > 0 and remaining == 0 and unresolved == 0,
                    canClose=False, closureBlocker="APPROVAL_EVIDENCE_UNAVAILABLE",
                    missing=[dict(r) for r in missing], offset=offset,
                    nextOffset=offset+limit if offset+limit < remaining else None)

    def _remaining_query(self):
        return (" FROM obligations o WHERE o.task_id=? AND NOT EXISTS "
                "(SELECT 1 FROM results r WHERE r.task_id=o.task_id AND r.key=o.key)")

    def _has_remaining(self, task_id):
        return self.db.execute("SELECT 1" + self._remaining_query() + " LIMIT 1", (task_id,)).fetchone() is not None

    def _remaining_count(self, task_id):
        return self.db.execute("SELECT COUNT(*)" + self._remaining_query(), (task_id,)).fetchone()[0]

    def _checkpoint(self, task_id, attempt_id, state, reason):
        t0 = time.perf_counter()
        seq = (self.db.execute("SELECT MAX(sequence) FROM checkpoints WHERE task_id=?", (task_id,)).fetchone()[0] or 0) + 1
        t = self.db.execute("SELECT lease_gen, scope_digest FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        done = self.db.execute("SELECT COUNT(*) FROM results WHERE task_id=?", (task_id,)).fetchone()[0]
        inp = self.db.execute("SELECT input_digest FROM task_inputs WHERE task_id=?", (task_id,)).fetchone()
        refs = [r[0] for r in self.db.execute(
            "SELECT artifact_ref FROM artifacts WHERE task_id=? ORDER BY key", (task_id,))]
        self._hit("checkpoint_write")
        self.db.execute("""INSERT INTO checkpoints(checkpoint_id,task_id,attempt_id,lease_gen,sequence,state,reason,
            committed_count,remaining_count,scope_digest,input_digest,result_artifact_refs) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (f"CP-{task_id}-{seq}", task_id, attempt_id, t["lease_gen"], seq, state, reason,
                         done, self._remaining_count(task_id), t["scope_digest"], inp[0] if inp else "", json.dumps(refs)))
        self.timings["checkpoint"].append(time.perf_counter() - t0)

    # ---- control ----
    def request_pause(self, task_id, now=0.0):
        with self._tx():
            st = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (task_id,)).fetchone()[0]
            self._set_task(task_id, "PAUSE_REQUESTED" if st in LIVE_TASK else "PAUSED", "USER_PAUSE", now)

    def cancel_impact(self, task_id, offset=0, limit=100):
        """Find direct and transitive dependents without changing their state."""
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise LedgerError("invalid cancellation impact page")
        task = self.db.execute("SELECT state,lease_gen FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if not task:
            raise LedgerError("unknown task")
        cte = """WITH RECURSIVE affected(id) AS (
              SELECT task_id FROM task_deps WHERE depends_on=?
              UNION SELECT d.task_id FROM task_deps d JOIN affected a ON d.depends_on=a.id
            ) """
        fingerprint = sha256(json.dumps([task_id, *task], separators=(",", ":")).encode())
        rows, total = [], 0
        cursor = self.db.execute(cte + """SELECT t.task_id,t.state,t.lease_gen FROM tasks t
              JOIN affected a ON t.task_id=a.id WHERE t.task_id!=? ORDER BY t.task_id""",
                                 (task_id, task_id))
        for row in cursor:
            fingerprint.update(json.dumps(list(row), separators=(",", ":")).encode() + b"\n")
            if offset <= total < offset + limit:
                rows.append(dict(task_id=row["task_id"], state=row["state"]))
            total += 1
        return dict(task=task_id, total=total, offset=offset, nextOffset=offset+limit if offset+limit<total else None,
                    dependents=rows, impactDigest=fingerprint.hexdigest())

    def request_cancel(self, task_id, now=0.0, *, expected_state=None, generation=None, actor=None, reason=None,
                       impact_digest=None):
        """Fence active output immediately; external stop still needs confirmation."""
        with self._tx():
            row = self.db.execute("SELECT state,attempt_id,lease_gen FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if not row:
                raise LedgerError("unknown task")
            if expected_state is not None and (row["state"], row["lease_gen"]) != (expected_state, generation):
                raise LedgerError("task changed before cancellation")
            if impact_digest is not None and self.cancel_impact(task_id, limit=1)["impactDigest"] != impact_digest:
                raise LedgerError("dependency impact changed before cancellation")
            if row["state"] == "CANCEL_REQUESTED":
                raise LedgerError("external stop confirmation required")
            if row["state"] in LIVE_TASK:
                self._set_task(task_id, "CANCEL_REQUESTED", "USER_CANCEL_REQUEST", now, expires=None)
            else:
                self._set_task(task_id, "CANCELLED", "USER_CANCEL", now, expires=None, worker=None)
                if row["attempt_id"] is not None:
                    self._checkpoint(task_id, row["attempt_id"], "CANCELLED", "USER_CANCEL")
            self._event(task_id, "CANCEL_REQUEST", dict(actor=actor, reason=reason), now)

    def confirm_cancel(self, task_id, attempt_id, generation, now=0.0, *, actor=None, reason=None):
        """Record an operator-confirmed stop for the exact fenced attempt."""
        with self._tx():
            row = self.db.execute("SELECT state,attempt_id,lease_gen FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if (not row or row["state"] != "CANCEL_REQUESTED" or row["attempt_id"] != attempt_id
                    or row["lease_gen"] != generation):
                raise LedgerError("cancel request or attempt changed")
            self._set_attempt(attempt_id, "INTERRUPTED", now)
            self._set_task(task_id, "CANCELLED", "USER_CANCEL_CONFIRMED", now, expires=None, worker=None)
            self._checkpoint(task_id, attempt_id, "CANCELLED", "USER_CANCEL_CONFIRMED")
            self._event(task_id, "CANCEL_CONFIRMED", dict(attempt=attempt_id, actor=actor, reason=reason), now)

    def request_plan_pause(self, plan_id, *, actor=None, reason=None, now=None):
        """Stops new leases for the whole plan; running attempts finish to a safe checkpoint."""
        with self._tx():
            changed = self.db.execute("UPDATE plans SET state='PAUSED' WHERE plan_id=? AND state='ACTIVE'", (plan_id,))
            if changed.rowcount != 1:
                raise LedgerError("plan is not active")
            self._event(None, "PLAN_PAUSED", dict(plan=plan_id, actor=actor, reason=reason), now)

    def resume_plan(self, plan_id, *, actor=None, reason=None, now=None):
        with self._tx():
            changed = self.db.execute("UPDATE plans SET state='ACTIVE' WHERE plan_id=? AND state='PAUSED'", (plan_id,))
            if changed.rowcount != 1:
                raise LedgerError("plan is not paused")
            self._event(None, "PLAN_RESUMED", dict(plan=plan_id, actor=actor, reason=reason), now)

    def requeue(self, task_id, now=0.0, reason="RESUME"):
        with self._tx():
            if reason == "MANUAL_RESUME":
                row = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (task_id,)).fetchone()
                if not row or row[0] not in ("PAUSED", "PARTIAL", "RETRY_WAIT", "FAILED"):
                    raise LedgerError("task cannot be resumed in its current state")
                live = self.db.execute("SELECT 1 FROM attempts WHERE task_id=? AND state IN "
                                       "('CREATED','RUNNING','RESULT_STAGED') LIMIT 1", (task_id,)).fetchone()
                if live:
                    raise LedgerError("active attempt must reach a checkpoint before resume")
            self._set_task(task_id, "READY", reason, now)

    def record_error(self, task_id, attempt_id, kind, detail, now=0.0):
        self.db.execute("INSERT INTO errors(ts,task_id,attempt_id,kind,detail) VALUES(?,?,?,?,?)",
                        (now, task_id, attempt_id, kind, json.dumps(detail, sort_keys=True)))

    def block_task(self, task_id, reason, now=0.0):
        """Missing required reference/dependency/budget/approval: BLOCKED (distinct from RETRY_WAIT/STALE/PAUSED)."""
        with self._tx():
            self._set_task(task_id, "BLOCKED", reason, now, expires=None, worker=None)
            self.record_error(task_id, None, "BLOCKED", {"reason": reason}, now)

    def unblock(self, task_id, now=0.0):
        with self._tx():
            self._set_task(task_id, "READY", "UNBLOCKED", now)

    def mark_resource_wait(self, attempt_id, generation, reason, now):
        """Stop a fenced attempt for an external resource hold without consuming retries."""
        if reason not in ("QUOTA_EXHAUSTED", "RATE_LIMIT"):
            raise LedgerError("unsupported resource hold")
        with self._tx():
            self._require_current(attempt_id, generation, now)
            tid = self._attempt_task(attempt_id)
            state = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()[0]
            target = "PAUSED" if state == "PAUSE_REQUESTED" else "RETRY_WAIT"
            self._set_attempt(attempt_id, "INTERRUPTED", now)
            self._set_task(tid, target, reason, now, worker=None, expires=None, retry_not_before=None)
            self.record_error(tid, attempt_id, reason, {"releaseTime": None}, now)
            self._checkpoint(tid, attempt_id, target, reason)

    def mark_retry_wait(self, attempt_id, generation, reason, now=0.0, max_retries=None):
        """Limit: argument, else stored task policy, else 3 (legacy default). Stored wait_seconds sets
        retry_not_before; without a wait policy the release time stays unknown (not guessed)."""
        with self._tx():
            self._require_current(attempt_id, generation)
            tid = self._attempt_task(attempt_id)
            pol = self.get_task_policy(tid) or {}
            if max_retries is None:
                max_retries = pol.get("max_retries")
                if max_retries is None:
                    max_retries = 3
            n = self.db.execute("SELECT retries FROM tasks WHERE task_id=?", (tid,)).fetchone()[0] + 1
            ok = n <= max_retries
            nb = now + pol["wait_seconds"] if ok and pol.get("wait_seconds") is not None else None
            self._set_attempt(attempt_id, "INTERRUPTED", now)
            self._set_task(tid, "RETRY_WAIT" if ok else "FAILED", reason, now, retries=n, worker=None, expires=None,
                           retry_not_before=nb)
            self.record_error(tid, attempt_id, reason, {"retries": n, "max": max_retries}, now)
            self._checkpoint(tid, attempt_id, "RETRY_WAIT" if ok else "FAILED", reason)

    def mark_stale(self, task_id, scope_digest, now=0.0):
        """Source/viewpoint/contract change: task results no longer apply."""
        with self._tx():
            if self.db.execute("SELECT scope_digest FROM tasks WHERE task_id=?", (task_id,)).fetchone()[0] != scope_digest:
                self._set_task(task_id, "STALE", "SCOPE_CHANGED", now)
                return True
            return False

    # ---- recovery ----
    def startup_check(self):
        try:
            res = [r[0] for r in self.db.execute("PRAGMA integrity_check")]
        except sqlite3.DatabaseError as exc:
            return [f"db: {exc}"]
        probs = [] if res == ["ok"] else [f"db: integrity_check {res[:3]}"]
        have = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        probs += [f"db: missing table {t}" for t in REQUIRED_TABLES if t not in have]
        if probs:
            return probs
        for q, msg in (("SELECT task_id FROM tasks WHERE plan_id NOT IN (SELECT plan_id FROM plans)", "task without plan"),
                       ("SELECT task_id FROM results WHERE task_id NOT IN (SELECT task_id FROM tasks)", "result without task"),
                       ("SELECT task_id FROM artifacts a WHERE NOT EXISTS "
                        "(SELECT 1 FROM results r WHERE r.task_id=a.task_id AND r.key=a.key)", "artifact ref without result")):
            probs += [f"db: {msg} {r[0]}" for r in self.db.execute(q)]
        return probs

    def restore(self):
        """Rebuild per-task state and remaining obligations from the ledger alone."""
        return {r["task_id"]: {"state": r["state"], "remaining": self.remaining(r["task_id"])}
                for r in self.db.execute("SELECT task_id, state FROM tasks ORDER BY task_id").fetchall()}

    def _valid_results(self, task_id):
        done, invalid = set(), set()
        for row in self.db.execute("""SELECT r.key, r.digest, r.payload, a.task_id attempt_task, a.state
                FROM results r LEFT JOIN attempts a USING(attempt_id) WHERE r.task_id=?""", (task_id,)):
            if (not isinstance(row["payload"], str) or digest_of(row["payload"]) != row["digest"]
                    or row["attempt_task"] != task_id or row["state"] != "COMMITTED"):
                invalid.add(row["key"])
            else:
                done.add(row["key"])
        return done, invalid

    def preview_task(self, task_id, offset=0, limit=50):
        """Read-only, bounded recovery information for the execution management view."""
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise LedgerError("invalid preview page")
        row = self.db.execute("""SELECT t.*, p.digest plan_digest, p.state plan_state FROM tasks t
            JOIN plans p USING(plan_id) WHERE task_id=?""", (task_id,)).fetchone()
        if row is None:
            raise LedgerError("unknown task")
        expected = {r[0] for r in self.db.execute("SELECT key FROM obligations WHERE task_id=?", (task_id,))}
        done, invalid = self._valid_results(task_id)
        problems = ["RESULT_INTEGRITY_FAILED:" + key for key in sorted(invalid)]
        problems += [kind + ":" + key for kind, key in self.verify_artifacts(task_id)]
        remaining = sorted(expected - done)
        checkpoint = self.db.execute("SELECT * FROM checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1",
                                     (task_id,)).fetchone()
        attempts = [dict(r) for r in self.db.execute("""SELECT attempt_id,worker,generation,state FROM attempts
            WHERE task_id=? ORDER BY generation DESC LIMIT 20""", (task_id,))]
        dependencies = [dict(r) for r in self.db.execute("""SELECT d.depends_on, t.state FROM task_deps d
            LEFT JOIN tasks t ON t.task_id=d.depends_on WHERE d.task_id=? ORDER BY d.depends_on""", (task_id,))]
        inp = self.db.execute("SELECT input_digest,source_version,viewpoint_version,contract_version "
                              "FROM task_inputs WHERE task_id=?", (task_id,)).fetchone()
        return {"taskId": task_id, "planId": row["plan_id"], "planDigest": row["plan_digest"],
                "planState": row["plan_state"], "state": row["state"], "reason": row["reason"],
                "scopeDigest": row["scope_digest"], "leaseGeneration": row["lease_gen"],
                "leaseExpires": row["expires"], "input": dict(inp) if inp else None,
                "expectedCount": len(expected), "committedCount": len(done & expected),
                "remainingCount": len(remaining), "remaining": remaining[offset:offset + limit],
                "nextOffset": offset + limit if offset + limit < len(remaining) else None,
                "attempts": attempts, "checkpoint": dict(checkpoint) if checkpoint else None,
                "dependencies": dependencies, "policy": self.get_task_policy(task_id),
                "problems": problems, "requiresRevalidation": True}

    def preview_recovery(self, task_id, expected, *, now, plan_digest=None, versions=None, checks=None,
                         offset=0, limit=50):
        """Read-only preflight. Never expire leases, requeue, or change checkpoints."""
        own = not self.db.in_transaction
        if own:
            self.db.execute("BEGIN")
        try:
            view = self.preview_task(task_id, offset, limit)
            stored = {r[0] for r in self.db.execute("SELECT key FROM obligations WHERE task_id=?", (task_id,))}
            expected = set(expected)
            done, invalid = self._valid_results(task_id)
            blockers = list(view["problems"])
            cps = self.db.execute("SELECT c.sequence,c.scope_digest,c.lease_gen,c.committed_count,c.remaining_count,"
                                  "a.task_id AS attempt_task,a.generation FROM checkpoints c LEFT JOIN attempts a "
                                  "ON a.attempt_id=c.attempt_id WHERE c.task_id=? ORDER BY c.sequence", (task_id,))
            for seq, cp in enumerate(cps, 1):
                if (cp["sequence"] != seq or cp["scope_digest"] != view["scopeDigest"]
                        or cp["attempt_task"] != task_id or cp["generation"] != cp["lease_gen"]
                        or cp["committed_count"] + cp["remaining_count"] != len(stored)):
                    blockers.append("CHECKPOINT_INTEGRITY_FAILED")
                    break
            cp = self.db.execute("SELECT * FROM checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1",
                                 (task_id,)).fetchone()
            if cp is not None:
                known = {r[0] for r in self.db.execute("SELECT artifact_ref FROM artifacts WHERE task_id=?", (task_id,))}
                try:
                    refs = json.loads(cp["result_artifact_refs"])
                    valid_refs = isinstance(refs, list) and all(isinstance(r, str) for r in refs) and set(refs) <= known
                except (ValueError, TypeError):
                    valid_refs = False
                if (not valid_refs or cp["committed_count"] > len(done) or
                        (view["input"] and cp["input_digest"] != view["input"]["input_digest"])):
                    blockers.append("CHECKPOINT_INTEGRITY_FAILED")
            if stored != expected or not done <= expected:
                blockers.append("OBLIGATION_SET_MISMATCH")
            if plan_digest is not None and view["planDigest"] != plan_digest:
                blockers.append("PLAN_DIGEST_CHANGED")
            for key, value in (versions or {}).items():
                if key not in ("source_version", "viewpoint_version", "contract_version"):
                    raise LedgerError("invalid recovery version")
                if not view["input"] or view["input"].get(key) != value:
                    blockers.append(key.upper() + "_CHANGED")
            for key, value in (checks or {}).items():
                if value is False:
                    blockers.append(key.upper() + "_UNAVAILABLE")
            waiting = [d["depends_on"] for d in view["dependencies"] if d["state"] != "COMPLETE"]
            live = view["state"] in ("RUNNING", "PAUSE_REQUESTED") and (view["leaseExpires"] or 0) > now
            staged = self.db.execute("SELECT COUNT(*) FROM staging s JOIN attempts a USING(attempt_id) "
                                     "WHERE a.task_id=?", (task_id,)).fetchone()[0]
            conflicts = self.db.execute("SELECT COUNT(*) FROM conflicts WHERE task_id=?", (task_id,)).fetchone()[0]
            if conflicts:
                blockers.append("CONFLICT_REVIEW_REQUIRED")
            view.update(recoveryPreview=dict(blockers=sorted(set(blockers)), waiting=waiting, liveLease=live,
                stagedCount=staged, conflictCount=conflicts, validCommittedCount=len(done & expected),
                remainingCount=len(expected - done), checks=checks or {},
                state="BLOCKED" if blockers else "WAITING" if waiting or live else "REVALIDATE_ON_RESUME"))
            return view
        finally:
            if own:
                self.db.execute("ROLLBACK")

    def _try_state(self, tid, new, reason, now):
        cur = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()[0]
        if new in TASK_TRANSITIONS[cur]:
            with self._tx():
                self._set_task(tid, new, reason, now, expires=None, worker=None)
            return True
        return False

    def recover(self, now, expected, force=False, plan_digests=None, current_versions=None, checks=None):
        """expected: {task_id: set(keys)} independent from the ledger. Returns a preview with E-C per task plus
        blocked/stale/waiting. plan_digests {plan_id: digest}; current_versions {task_id: {source_version,
        viewpoint_version, contract_version}}; checks {"budget": bool, "model_capable": bool,
        "approved": bool | {task_id: bool}} are re-checked at restart (False blocks)."""
        report = {"tasks": {}, "problems": self.startup_check(), "blocked": {}, "stale": {}, "waiting": {}}
        if report["problems"]:
            return report
        self.expire_leases(now, force=force, task_ids=list(expected))
        checks = checks or {}
        for pid, dg in (plan_digests or {}).items():
            row = self.db.execute("SELECT digest FROM plans WHERE plan_id=?", (pid,)).fetchone()
            if row is None:
                report["problems"].append(f"{pid}: missing plan")
            elif row[0] != dg:
                report["problems"].append(f"{pid}: plan digest differs")
                with self._tx():
                    self.db.execute("UPDATE plans SET state='STALE' WHERE plan_id=?", (pid,))
                for r in self.db.execute("SELECT task_id FROM tasks WHERE plan_id=?", (pid,)).fetchall():
                    report["stale"][r[0]] = "PLAN_DIGEST_CHANGED"
        for tid, keys in expected.items():
            keys = set(keys)
            t = self.db.execute("SELECT state, scope_digest FROM tasks WHERE task_id=?", (tid,)).fetchone()
            if t is None:
                report["problems"].append(f"{tid}: missing task")
                continue
            state = t["state"]
            stored = {r[0] for r in self.db.execute("SELECT key FROM obligations WHERE task_id=?", (tid,))}
            done, invalid = self._valid_results(tid)
            for key in sorted(invalid):
                report["problems"].append(f"{tid}: result integrity failed {key}")
            if stored != keys:
                report["problems"].append(f"{tid}: obligation set differs from expected")
            if not (done | invalid) <= keys:
                report["problems"].append(f"{tid}: result outside expected set")
            checkpoint_problems = len(report["problems"])
            cp = self.db.execute("SELECT * FROM checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1",
                                 (tid,)).fetchone()
            if cp is not None and cp["committed_count"] > len(done):
                report["problems"].append(f"{tid}: checkpoint claims more than committed results")
            inp = self.db.execute("SELECT * FROM task_inputs WHERE task_id=?", (tid,)).fetchone()
            cps = self.db.execute("SELECT c.sequence,c.scope_digest,c.lease_gen,c.committed_count,c.remaining_count,"
                                  "a.task_id AS attempt_task,a.generation FROM checkpoints c LEFT JOIN attempts a "
                                  "ON a.attempt_id=c.attempt_id WHERE c.task_id=? ORDER BY c.sequence", (tid,))
            for seq, item in enumerate(cps, 1):
                if item["sequence"] != seq:
                    report["problems"].append(f"{tid}: checkpoint sequence not contiguous")
                    break
                if (item["scope_digest"] != t["scope_digest"] or item["attempt_task"] != tid
                        or item["generation"] != item["lease_gen"]
                        or item["committed_count"] + item["remaining_count"] != len(stored)):
                    report["problems"].append(f"{tid}: checkpoint scope or attempt differs")
                    break
            if cp is not None and inp is not None and cp["input_digest"] != inp["input_digest"]:
                report["problems"].append(f"{tid}: checkpoint input digest differs")
            if cp is not None:
                known = {r[0] for r in self.db.execute("SELECT artifact_ref FROM artifacts WHERE task_id=?", (tid,))}
                try:
                    cp_refs = json.loads(cp["result_artifact_refs"])
                    refs_valid = isinstance(cp_refs, list) and all(isinstance(r, str) for r in cp_refs)
                except (ValueError, TypeError):
                    refs_valid = False
                if not refs_valid or not set(cp_refs) <= known:
                    report["problems"].append(f"{tid}: checkpoint artifact refs unknown")
            checkpoint_invalid = len(report["problems"]) > checkpoint_problems
            want = (current_versions or {}).get(tid)
            if want and inp is not None and tid not in report["stale"]:
                for k in ("source_version", "viewpoint_version", "contract_version"):
                    if k in want and want[k] != inp[k]:
                        report["stale"][tid] = f"{k.upper()}_CHANGED"
                        report["problems"].append(f"{tid}: {k} changed")
                        break
            if tid in report["stale"]:
                self._try_state(tid, "STALE", report["stale"][tid], now)
            else:
                reason = None
                aprobs = self.verify_artifacts(tid)
                if invalid:
                    reason = "RESULT_INTEGRITY_FAILED"
                elif aprobs:
                    reason = aprobs[0][0]
                    report["problems"] += [f"{tid}: {k} {key}" for k, key in aprobs]
                elif checkpoint_invalid:
                    reason = "CHECKPOINT_INTEGRITY_FAILED"
                elif stored != keys or not done <= keys:
                    reason = "OBLIGATION_SET_MISMATCH"
                elif checks.get("budget") is False:
                    reason = "BUDGET_UNAVAILABLE"
                elif checks.get("model_capable") is False:
                    reason = "MODEL_INCAPABLE"
                else:
                    ap = checks.get("approved")
                    if ap is False or (isinstance(ap, dict) and ap.get(tid) is False):
                        reason = "APPROVAL_MISSING"
                unmet = [r[0] for r in self.db.execute("""SELECT d.depends_on FROM task_deps d LEFT JOIN tasks u
                    ON u.task_id=d.depends_on WHERE d.task_id=? AND (u.state IS NULL OR u.state!='COMPLETE')""", (tid,))]
                if unmet:
                    report["waiting"][tid] = unmet
                if reason:
                    report["blocked"][tid] = reason
                    if state in ("READY", "PARTIAL", "RUNNING", "COMPLETE"):
                        self._try_state(tid, "BLOCKED", reason, now)
            cur = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()[0]
            staged = self.db.execute("""SELECT COUNT(*) FROM staging s JOIN attempts a USING(attempt_id)
                WHERE a.task_id=?""", (tid,)).fetchone()[0]
            conflicts = self.db.execute("SELECT COUNT(*) FROM conflicts WHERE task_id=?", (tid,)).fetchone()[0]
            report["tasks"][tid] = {"state": cur if (tid in report["stale"] or tid in report["blocked"]) else state,
                                    "committed": sorted(done & keys), "remaining": sorted(keys - done),
                                    "staged": staged, "conflicts": conflicts}
            if cur == "PARTIAL":
                self.requeue(tid, now, "RECOVERED")
        return report

    def handoff_package(self, task_id, source_digest, viewpoint, contract, independent=False):
        """Context-free package: no chat history, no credentials; prior answers only for non-independent passes."""
        keys = self.remaining(task_id)
        pkg = {"taskId": task_id, "sourceDigest": source_digest, "viewpoint": viewpoint, "outputContract": contract,
               "remainingObligations": keys, "independentPass": independent,
               "scopeDigest": self.db.execute("SELECT scope_digest FROM tasks WHERE task_id=?", (task_id,)).fetchone()[0]}
        if not independent:
            pkg["acceptedResultDigests"] = {r["key"]: r["digest"] for r in self.db.execute(
                "SELECT key,digest FROM results WHERE task_id=?", (task_id,))}
        pkg["packageDigest"] = digest_of(json.dumps(pkg, sort_keys=True))
        return pkg


class _Tx:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")

    def __exit__(self, et, ev, tb):
        self.db.execute("ROLLBACK" if et else "COMMIT")
        return False
