"""Persistent, conservative provider request budget for a task."""
from contextlib import closing
import sqlite3


class TaskBudgetExhausted(RuntimeError):
    """The task cannot reserve the requested number of provider attempts."""


class TaskDispatchBudget:
    def __init__(self, path, limit, output_limit=None):
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ValueError("task request limit must be a positive integer")
        if output_limit is not None and (type(output_limit) is not int or output_limit < 1):
            raise ValueError("task output token limit must be a positive integer")
        self.path, self.limit, self.output_limit = path, limit, output_limit
        with closing(sqlite3.connect(path, timeout=15)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS task_dispatch_budgets (
                task_id TEXT NOT NULL, snapshot_id TEXT NOT NULL, profile_id TEXT NOT NULL,
                reserved INTEGER NOT NULL, request_limit INTEGER,
                PRIMARY KEY(task_id, snapshot_id, profile_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS task_output_budgets (
                task_id TEXT, snapshot_id TEXT, profile_id TEXT, reserved INTEGER NOT NULL,
                unknown INTEGER NOT NULL, token_limit INTEGER,
                PRIMARY KEY(task_id,snapshot_id,profile_id))""")

    def status(self, task):
        key = (task.task_id, task.snapshot_id, task.profile_id)
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            row = db.execute("""SELECT reserved, request_limit FROM task_dispatch_budgets
                WHERE task_id=? AND snapshot_id=? AND profile_id=?""", key).fetchone()
            output = db.execute("""SELECT reserved,unknown,token_limit FROM task_output_budgets
                WHERE task_id=? AND snapshot_id=? AND profile_id=?""", key).fetchone()
        reserved, stored_limit = row if row else (0, None)
        limits = [n for n in (stored_limit, self.limit) if n is not None]
        limit = min(limits) if limits else None
        result = dict(reserved=reserved, limit=limit, remaining=None if limit is None else max(0, limit-reserved))
        tokens, unknown, stored_tokens = output or (0, int(bool(reserved)), None)
        limits = [n for n in (stored_tokens, self.output_limit) if n is not None]
        if limits:
            cap = min(limits)
            result["outputTokens"] = dict(reserved=tokens, unknown=bool(unknown), limit=cap,
                                          remaining=None if unknown else max(0, cap-tokens))
        return result

    def reserve(self, task, requests=1, output_tokens=None):
        if type(requests) is not int or requests < 1:
            raise ValueError("invalid request reservation")
        if output_tokens is not None and (type(output_tokens) is not int or output_tokens < 1):
            raise ValueError("invalid output token reservation")
        key = (task.task_id, task.snapshot_id, task.profile_id)
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("""SELECT reserved FROM task_dispatch_budgets
                WHERE task_id=? AND snapshot_id=? AND profile_id=?""", key).fetchone()
            db.execute("INSERT OR IGNORE INTO task_output_budgets VALUES (?,?,?,0,?,?)",
                       (*key, int(bool(prior and prior[0])), self.output_limit))
            tokens, unknown, cap = db.execute("""SELECT reserved,unknown,token_limit FROM task_output_budgets
                WHERE task_id=? AND snapshot_id=? AND profile_id=?""", key).fetchone()
            limits = [n for n in (cap, self.output_limit) if n is not None]
            cap = min(limits) if limits else None
            db.execute("""UPDATE task_output_budgets SET token_limit=?
                WHERE task_id=? AND snapshot_id=? AND profile_id=?""",
                (cap, *key))
            db.execute("INSERT OR IGNORE INTO task_dispatch_budgets VALUES (?, ?, ?, 0, ?)",
                       (*key, self.limit))
            # A restart may tighten the limit, but cannot silently raise it.
            if self.limit is not None:
                db.execute("""UPDATE task_dispatch_budgets
                    SET request_limit=CASE WHEN request_limit IS NULL THEN ? ELSE min(request_limit, ?) END
                    WHERE task_id=? AND snapshot_id=? AND profile_id=?""", (self.limit, self.limit, *key))
            used, request_cap = db.execute("""SELECT reserved,request_limit FROM task_dispatch_budgets
                WHERE task_id=? AND snapshot_id=? AND profile_id=?""", key).fetchone()
            error = None
            if request_cap is not None and used + requests > request_cap:
                error = "task provider request budget exhausted"
            elif cap is not None and (unknown or output_tokens is None or tokens + output_tokens > cap):
                error = "task output token budget exhausted or unknown"
            if not error:
                db.execute("""UPDATE task_dispatch_budgets SET reserved=reserved+?
                    WHERE task_id=? AND snapshot_id=? AND profile_id=?""", (requests, *key))
                db.execute("""UPDATE task_output_budgets SET reserved=?,unknown=?
                    WHERE task_id=? AND snapshot_id=? AND profile_id=?""",
                    (tokens + (output_tokens or 0), int(bool(unknown or output_tokens is None)), *key))
        if error:
            raise TaskBudgetExhausted(error)
