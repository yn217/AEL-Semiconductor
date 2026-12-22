"""Durable run ledger: task states, leases, checkpoints, idempotent result commit, recovery (SEC-011 candidate)."""
import json
import sqlite3
import time
from hashlib import sha256

TASK_TRANSITIONS = {
    "PLANNED": {"READY", "CANCELLED", "STALE", "SUPERSEDED"},
    "READY": {"LEASED", "PAUSED", "BLOCKED", "CANCELLED", "STALE", "SUPERSEDED"},
    "LEASED": {"RUNNING", "READY", "PAUSE_REQUESTED", "CANCELLED", "STALE"},
    "RUNNING": {"PARTIAL", "COMPLETE", "READY", "PAUSE_REQUESTED", "RETRY_WAIT", "FAILED",
                "BLOCKED", "CANCELLED", "STALE"},
    "PAUSE_REQUESTED": {"PAUSED", "PARTIAL", "COMPLETE", "READY", "CANCELLED", "STALE"},
    "PAUSED": {"READY", "CANCELLED", "STALE"},
    "PARTIAL": {"READY", "PAUSED", "CANCELLED", "STALE", "BLOCKED"},
    "RETRY_WAIT": {"READY", "FAILED", "CANCELLED", "STALE"},
    "BLOCKED": {"READY", "CANCELLED", "STALE"},
    "FAILED": {"READY", "CANCELLED"},
    "COMPLETE": {"STALE", "SUPERSEDED"},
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
  expires REAL, retries INTEGER NOT NULL DEFAULT 0, reason TEXT);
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
  UNIQUE(task_id,sequence));
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, task_id TEXT, kind TEXT, detail TEXT);
"""


class LedgerError(Exception):
    pass


def digest_of(payload):
    return sha256(payload.encode("utf-8")).hexdigest()


class RunLedger:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path), isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.fault = None  # test hook: callable(point) may raise to simulate a crash

    def close(self):
        self.db.close()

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

    def _set_attempt(self, attempt_id, new):
        row = self.db.execute("SELECT state FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
        if new not in ATTEMPT_TRANSITIONS[row["state"]]:
            raise LedgerError(f"illegal attempt transition {row['state']} -> {new}")
        self.db.execute("UPDATE attempts SET state=? WHERE attempt_id=?", (new, attempt_id))

    # ---- plan ----
    def create_plan(self, plan_id, plan_digest, tasks):
        """tasks: {task_id: {"scope_digest": str, "obligations": [keys]}}"""
        with self._tx():
            self.db.execute("INSERT INTO plans VALUES(?,?,'ACTIVE')", (plan_id, plan_digest))
            for tid, spec in tasks.items():
                keys = list(spec["obligations"])
                if len(set(keys)) != len(keys) or not keys:
                    raise LedgerError(f"{tid}: obligations must be unique and non-empty")
                self.db.execute("INSERT INTO tasks(task_id,plan_id,state,scope_digest) VALUES(?,?,'PLANNED',?)",
                                (tid, plan_id, spec["scope_digest"]))
                self.db.executemany("INSERT INTO obligations VALUES(?,?)", [(tid, k) for k in keys])
                self._set_task(tid, "READY", "PLAN_CREATED")

    # ---- lease ----
    def lease(self, worker, now, ttl):
        """Atomically lease one READY task; returns (task_id, attempt_id, generation) or None."""
        with self._tx():
            row = self.db.execute("""SELECT t.task_id, t.lease_gen FROM tasks t JOIN plans p USING(plan_id)
                WHERE t.state='READY' AND p.state='ACTIVE' ORDER BY t.task_id LIMIT 1""").fetchone()
            if row is None:
                return None
            gen = row["lease_gen"] + 1
            attempt = f"{row['task_id']}-ATT-{gen}"
            self.db.execute("INSERT INTO attempts VALUES(?,?,?,?,'CREATED')", (attempt, row["task_id"], worker, gen))
            self._set_task(row["task_id"], "LEASED", "LEASE", now, lease_gen=gen, attempt_id=attempt,
                           worker=worker, expires=now + ttl)
            return row["task_id"], attempt, gen

    def start(self, attempt_id, generation):
        with self._tx():
            self._require_current(attempt_id, generation)
            self._set_attempt(attempt_id, "RUNNING")
            tid = self._attempt_task(attempt_id)
            self._set_task(tid, "RUNNING", "START")

    def heartbeat(self, attempt_id, generation, now, ttl):
        with self._tx():
            self._require_current(attempt_id, generation)
            self.db.execute("UPDATE tasks SET expires=? WHERE attempt_id=?", (now + ttl, attempt_id))

    def _attempt_task(self, attempt_id):
        return self.db.execute("SELECT task_id FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()[0]

    def _require_current(self, attempt_id, generation):
        r = self.db.execute("""SELECT a.state a_state, a.generation, t.attempt_id cur, t.lease_gen
            FROM attempts a JOIN tasks t USING(task_id) WHERE a.attempt_id=?""", (attempt_id,)).fetchone()
        if r is None:
            raise LedgerError("unknown attempt")
        if r["cur"] != attempt_id or r["generation"] != generation or r["lease_gen"] != generation \
                or r["a_state"] not in LIVE_ATTEMPT:
            raise LedgerError("stale lease generation")

    def expire_leases(self, now, force=False):
        """Expire overdue leases (all live ones when force, e.g. on restart). Expiry is not proof the worker stopped."""
        out = []
        with self._tx():
            for r in self.db.execute("SELECT task_id, attempt_id FROM tasks WHERE state IN (?,?,?) AND (?=1 OR expires<?)",
                                     (*LIVE_TASK, 1 if force else 0, now)).fetchall():
                self._set_attempt(r["attempt_id"], "EXPIRED")
                self._set_task(r["task_id"], "READY", "LEASE_EXPIRED", now, expires=None, worker=None)
                self._checkpoint(r["task_id"], r["attempt_id"], "READY", "LEASE_EXPIRED")
                out.append(r["task_id"])
        return out

    # ---- results ----
    def stage_result(self, attempt_id, results):
        """Store unverified output in staging; never counts as done."""
        with self._tx():
            if self.db.execute("SELECT 1 FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone() is None:
                raise LedgerError("unknown attempt")
            for k, payload in results.items():
                self.db.execute("INSERT OR REPLACE INTO staging VALUES(?,?,?,?)",
                                (attempt_id, k, digest_of(payload), payload))
            st = self.db.execute("SELECT state FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()[0]
            if st == "RUNNING":
                self._set_attempt(attempt_id, "RESULT_STAGED")

    def commit_result(self, attempt_id, generation, now=0.0, valid_keys=None):
        """Commit staged results atomically. Idempotent per (task,key,digest); differing digests are conflicts."""
        summary = {"committed": [], "duplicate": [], "conflict": [], "rejected": []}
        try:
            with self._tx():
                self._require_current(attempt_id, generation)
                tid = self._attempt_task(attempt_id)
                allowed = {r[0] for r in self.db.execute("SELECT key FROM obligations WHERE task_id=?", (tid,))}
                staged = self.db.execute("SELECT key,digest,payload FROM staging WHERE attempt_id=?", (attempt_id,)).fetchall()
                self._hit("before_commit")
                for s in staged:
                    if s["key"] not in allowed or digest_of(s["payload"]) != s["digest"] \
                            or (valid_keys is not None and s["key"] not in valid_keys):
                        summary["rejected"].append(s["key"])
                        continue
                    old = self.db.execute("SELECT digest FROM results WHERE task_id=? AND key=?", (tid, s["key"])).fetchone()
                    if old is None:
                        self.db.execute("INSERT INTO results VALUES(?,?,?,?,?)",
                                        (tid, s["key"], s["digest"], attempt_id, s["payload"]))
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
                self._set_attempt(attempt_id, "COMMITTED")
                remaining = self.remaining(tid)
                pause = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()[0] == "PAUSE_REQUESTED"
                new = "COMPLETE" if not remaining else ("PAUSED" if pause else "PARTIAL")
                self._set_task(tid, new, "RESULT_COMMITTED", now, expires=None, worker=None)
                self._checkpoint(tid, attempt_id, new, "RESULT_COMMITTED")
                self._event(tid, "COMMIT", {k: len(v) for k, v in summary.items()}, now)
                self._hit("before_tx_end")
        except LedgerError as exc:
            if "stale lease" in str(exc):
                self._event(None, "STALE_RESULT_REJECTED", {"attempt": attempt_id, "generation": generation})
            raise
        return summary

    def remaining(self, task_id):
        return sorted(r[0] for r in self.db.execute(
            "SELECT key FROM obligations WHERE task_id=? AND key NOT IN (SELECT key FROM results WHERE task_id=?)",
            (task_id, task_id)))

    def _checkpoint(self, task_id, attempt_id, state, reason):
        seq = (self.db.execute("SELECT MAX(sequence) FROM checkpoints WHERE task_id=?", (task_id,)).fetchone()[0] or 0) + 1
        t = self.db.execute("SELECT lease_gen, scope_digest FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        done = self.db.execute("SELECT COUNT(*) FROM results WHERE task_id=?", (task_id,)).fetchone()[0]
        self.db.execute("INSERT INTO checkpoints VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (f"CP-{task_id}-{seq}", task_id, attempt_id, t["lease_gen"], seq, state, reason,
                         done, len(self.remaining(task_id)), t["scope_digest"]))

    # ---- control ----
    def request_pause(self, task_id, now=0.0):
        with self._tx():
            st = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (task_id,)).fetchone()[0]
            self._set_task(task_id, "PAUSE_REQUESTED" if st in LIVE_TASK else "PAUSED", "USER_PAUSE", now)

    def requeue(self, task_id, now=0.0, reason="RESUME"):
        with self._tx():
            self._set_task(task_id, "READY", reason, now)

    def mark_retry_wait(self, attempt_id, generation, reason, now=0.0, max_retries=3):
        with self._tx():
            self._require_current(attempt_id, generation)
            tid = self._attempt_task(attempt_id)
            n = self.db.execute("SELECT retries FROM tasks WHERE task_id=?", (tid,)).fetchone()[0] + 1
            self._set_attempt(attempt_id, "INTERRUPTED")
            self._set_task(tid, "RETRY_WAIT" if n <= max_retries else "FAILED", reason, now, retries=n, worker=None, expires=None)
            self._checkpoint(tid, attempt_id, "RETRY_WAIT" if n <= max_retries else "FAILED", reason)

    def mark_stale(self, task_id, scope_digest, now=0.0):
        """Source/viewpoint/contract change: task results no longer apply."""
        with self._tx():
            if self.db.execute("SELECT scope_digest FROM tasks WHERE task_id=?", (task_id,)).fetchone()[0] != scope_digest:
                self._set_task(task_id, "STALE", "SCOPE_CHANGED", now)
                return True
            return False

    # ---- recovery ----
    def recover(self, now, expected, force=False):
        """expected: {task_id: set(keys)} independent from the ledger. Returns preview with E-C per task."""
        self.expire_leases(now, force=force)
        report = {"tasks": {}, "problems": []}
        for tid, keys in expected.items():
            keys = set(keys)
            t = self.db.execute("SELECT state, scope_digest FROM tasks WHERE task_id=?", (tid,)).fetchone()
            if t is None:
                report["problems"].append(f"{tid}: missing task")
                continue
            stored = {r[0] for r in self.db.execute("SELECT key FROM obligations WHERE task_id=?", (tid,))}
            done = {r[0] for r in self.db.execute("SELECT key FROM results WHERE task_id=?", (tid,))}
            if stored != keys:
                report["problems"].append(f"{tid}: obligation set differs from expected")
            if not done <= keys:
                report["problems"].append(f"{tid}: result outside expected set")
            cp = self.db.execute("SELECT * FROM checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1", (tid,)).fetchone()
            if cp is not None and cp["committed_count"] > len(done):
                report["problems"].append(f"{tid}: checkpoint claims more than committed results")
            staged = self.db.execute("""SELECT COUNT(*) FROM staging s JOIN attempts a USING(attempt_id)
                WHERE a.task_id=?""", (tid,)).fetchone()[0]
            conflicts = self.db.execute("SELECT COUNT(*) FROM conflicts WHERE task_id=?", (tid,)).fetchone()[0]
            report["tasks"][tid] = {"state": t["state"], "committed": sorted(done & keys),
                                    "remaining": sorted(keys - done), "staged": staged, "conflicts": conflicts}
            if t["state"] == "PARTIAL":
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
