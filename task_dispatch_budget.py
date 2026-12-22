"""Persistent, conservative provider request budget for a task."""
from contextlib import closing
import sqlite3


class TaskBudgetExhausted(RuntimeError):
    """The task cannot reserve the requested number of provider attempts."""


class TaskDispatchBudget:
    def __init__(self, path, limit):
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ValueError("task request limit must be a positive integer")
        self.path, self.limit = path, limit
        with closing(sqlite3.connect(path, timeout=15)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS task_dispatch_budgets (
                task_id TEXT NOT NULL, snapshot_id TEXT NOT NULL, profile_id TEXT NOT NULL,
                reserved INTEGER NOT NULL, request_limit INTEGER,
                PRIMARY KEY(task_id, snapshot_id, profile_id))""")

    def status(self, task):
        key = (task.task_id, task.snapshot_id, task.profile_id)
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            row = db.execute("""SELECT reserved, request_limit FROM task_dispatch_budgets
                WHERE task_id=? AND snapshot_id=? AND profile_id=?""", key).fetchone()
        reserved, stored_limit = row if row else (0, None)
        limits = [n for n in (stored_limit, self.limit) if n is not None]
        limit = min(limits) if limits else None
        return dict(reserved=reserved, limit=limit, remaining=None if limit is None else max(0, limit-reserved))

    def reserve(self, task, requests=1):
        if type(requests) is not int or requests < 1:
            raise ValueError("invalid request reservation")
        key = (task.task_id, task.snapshot_id, task.profile_id)
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO task_dispatch_budgets VALUES (?, ?, ?, 0, ?)",
                       (*key, self.limit))
            # A restart may tighten the limit, but cannot silently raise it.
            if self.limit is not None:
                db.execute("""UPDATE task_dispatch_budgets
                    SET request_limit=CASE WHEN request_limit IS NULL THEN ? ELSE min(request_limit, ?) END
                    WHERE task_id=? AND snapshot_id=? AND profile_id=?""", (self.limit, self.limit, *key))
            changed = db.execute("""UPDATE task_dispatch_budgets SET reserved=reserved+?
                WHERE task_id=? AND snapshot_id=? AND profile_id=?
                AND (request_limit IS NULL OR reserved+?<=request_limit)""", (requests, *key, requests)).rowcount
        if not changed:
            raise TaskBudgetExhausted("task provider request budget exhausted")
