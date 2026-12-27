"""Durable run ledger: task states, leases, checkpoints, idempotent result commit, recovery (SEC-011 candidate)."""
import json
import os
import sqlite3
import time
from hashlib import sha256
from pathlib import Path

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
CREATE TABLE IF NOT EXISTS task_policy(task_id TEXT PRIMARY KEY, max_retries INTEGER, wait_seconds REAL,
  shrink_policy TEXT, manual_intervention TEXT, manual_deadline_policy TEXT);
CREATE TABLE IF NOT EXISTS errors(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, task_id TEXT, attempt_id TEXT,
  kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS artifacts(task_id TEXT NOT NULL, key TEXT NOT NULL, artifact_ref TEXT NOT NULL,
  digest TEXT NOT NULL, PRIMARY KEY(task_id,key));
"""

REQUIRED_TABLES = ("plans", "tasks", "obligations", "attempts", "staging", "results", "conflicts", "checkpoints",
                   "events", "plan_context", "task_inputs", "task_deps", "task_policy", "errors", "artifacts")


class LedgerError(Exception):
    pass


def digest_of(payload):
    return sha256(payload.encode("utf-8")).hexdigest()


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
    def create_plan(self, plan_id, plan_digest, tasks, context=None):
        """tasks: {task_id: {"scope_digest", "obligations": [keys], optional "input_manifest" (dict),
        "source_version", "viewpoint_version", "contract_version", "depends_on": [task_ids], "policy": {...}}}
        context: {"project", "snapshot", "profile", "budget_policy"}"""
        for tid, spec in tasks.items():
            if any(d not in tasks or d == tid for d in spec.get("depends_on", [])):
                raise LedgerError(f"{tid}: unknown or self dependency")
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
    def lease(self, worker, now, ttl, task_id=None):
        """Atomically lease one READY task with all dependencies COMPLETE; returns (task_id, attempt_id, generation) or None."""
        with self._tx():
            row = self.db.execute("""SELECT t.task_id, t.lease_gen FROM tasks t JOIN plans p USING(plan_id)
                WHERE t.state='READY' AND p.state='ACTIVE' AND (? IS NULL OR t.task_id=?) AND NOT EXISTS (
                  SELECT 1 FROM task_deps d JOIN tasks u ON u.task_id=d.depends_on
                  WHERE d.task_id=t.task_id AND u.state!='COMPLETE')
                ORDER BY t.task_id LIMIT 1""", (task_id, task_id)).fetchone()
            if row is None:
                return None
            gen = row["lease_gen"] + 1
            attempt = f"{row['task_id']}-ATT-{gen}"
            self.db.execute("INSERT INTO attempts VALUES(?,?,?,?,'CREATED')", (attempt, row["task_id"], worker, gen))
            self._set_task(row["task_id"], "LEASED", "LEASE", now, lease_gen=gen, attempt_id=attempt,
                           worker=worker, expires=now + ttl)
            self._hit("lease_before_commit")
        self._hit("lease_after_commit")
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
        self._hit("after_stage")

    def put_artifact(self, payload):
        """Immutable content-addressed artifact written before the DB reference is committed."""
        if self.artifact_dir is None:
            return None
        d = digest_of(payload)
        self.artifact_dir.mkdir(parents=True, exist_ok=True)
        final = self.artifact_dir / f"{d}.json"
        if not final.exists():
            self._hit("artifact_write")
            tmp = self.artifact_dir / f"{d}.tmp"
            tmp.write_text(payload, encoding="utf-8", newline="")
            os.replace(tmp, final)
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

    def commit_result(self, attempt_id, generation, now=0.0, valid_keys=None, manifest_digest=None,
                      versions=None, schema=None, require_evidence=False, evidence_check=None):
        """Commit staged results atomically. Idempotent per (task,key,digest); differing digests are conflicts.
        manifest_digest/versions (source/viewpoint/contract) must match the stored task inputs; schema is
        {"required": [fields]}; require_evidence needs a non-empty "evidence" list (optionally evidence_check)."""
        summary = {"committed": [], "duplicate": [], "conflict": [], "rejected": [], "reasons": {}}
        refs = {}
        try:
            if self.artifact_dir is not None:
                for s_ in self.db.execute("SELECT key,payload FROM staging WHERE attempt_id=?", (attempt_id,)).fetchall():
                    refs[s_["key"]] = self.put_artifact(s_["payload"])
            with self._tx():
                self._require_current(attempt_id, generation)
                tid = self._attempt_task(attempt_id)
                self._check_inputs(tid, manifest_digest, versions)
                allowed = {r[0] for r in self.db.execute("SELECT key FROM obligations WHERE task_id=?", (tid,))}
                staged = self.db.execute("SELECT key,digest,payload FROM staging WHERE attempt_id=?", (attempt_id,)).fetchall()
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
            elif digest_of(f.read_text(encoding="utf-8")) != a["digest"]:
                probs.append(("ARTIFACT_CORRUPT", k))
        return probs

    def remaining(self, task_id):
        return sorted(r[0] for r in self.db.execute(
            "SELECT key FROM obligations WHERE task_id=? AND key NOT IN (SELECT key FROM results WHERE task_id=?)",
            (task_id, task_id)))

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
                         done, len(self.remaining(task_id)), t["scope_digest"], inp[0] if inp else "", json.dumps(refs)))
        self.timings["checkpoint"].append(time.perf_counter() - t0)

    # ---- control ----
    def request_pause(self, task_id, now=0.0):
        with self._tx():
            st = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (task_id,)).fetchone()[0]
            self._set_task(task_id, "PAUSE_REQUESTED" if st in LIVE_TASK else "PAUSED", "USER_PAUSE", now)

    def request_plan_pause(self, plan_id):
        """Stops new leases for the whole plan; running attempts finish to a safe checkpoint."""
        with self._tx():
            self.db.execute("UPDATE plans SET state='PAUSED' WHERE plan_id=? AND state='ACTIVE'", (plan_id,))
            self._event(None, "PLAN_PAUSED", {"plan": plan_id})

    def resume_plan(self, plan_id):
        with self._tx():
            self.db.execute("UPDATE plans SET state='ACTIVE' WHERE plan_id=? AND state='PAUSED'", (plan_id,))
            self._event(None, "PLAN_RESUMED", {"plan": plan_id})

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
            self._set_attempt(attempt_id, "INTERRUPTED")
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
        self.expire_leases(now, force=force)
        report = {"tasks": {}, "problems": self.startup_check(), "blocked": {}, "stale": {}, "waiting": {}}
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
            t = self.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()
            if t is None:
                report["problems"].append(f"{tid}: missing task")
                continue
            state = t["state"]
            stored = {r[0] for r in self.db.execute("SELECT key FROM obligations WHERE task_id=?", (tid,))}
            done = {r[0] for r in self.db.execute("SELECT key FROM results WHERE task_id=?", (tid,))}
            if stored != keys:
                report["problems"].append(f"{tid}: obligation set differs from expected")
            if not done <= keys:
                report["problems"].append(f"{tid}: result outside expected set")
            cps = self.db.execute("SELECT * FROM checkpoints WHERE task_id=? ORDER BY sequence", (tid,)).fetchall()
            if cps and [c["sequence"] for c in cps] != list(range(1, len(cps) + 1)):
                report["problems"].append(f"{tid}: checkpoint sequence not contiguous")
            cp = cps[-1] if cps else None
            if cp is not None and cp["committed_count"] > len(done):
                report["problems"].append(f"{tid}: checkpoint claims more than committed results")
            inp = self.db.execute("SELECT * FROM task_inputs WHERE task_id=?", (tid,)).fetchone()
            if cp is not None and inp is not None and cp["input_digest"] != inp["input_digest"]:
                report["problems"].append(f"{tid}: checkpoint input digest differs")
            if cp is not None:
                known = {r[0] for r in self.db.execute("SELECT artifact_ref FROM artifacts WHERE task_id=?", (tid,))}
                if not set(json.loads(cp["result_artifact_refs"])) <= known:
                    report["problems"].append(f"{tid}: checkpoint artifact refs unknown")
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
                if aprobs:
                    reason = aprobs[0][0]
                    report["problems"] += [f"{tid}: {k} {key}" for k, key in aprobs]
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
                    if state in ("READY", "PARTIAL", "RUNNING"):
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
