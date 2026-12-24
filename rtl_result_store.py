"""Disk-backed, idempotent storage for validated RTL assignment results."""
import json
import sqlite3
import base64
from collections import OrderedDict
from threading import Lock
from contextlib import closing


class RtlResultStore:
    def __init__(self, path):
        self.path = path
        self._counts = OrderedDict()
        self._lock = Lock()
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS rtl_job_results (
                job_id TEXT NOT NULL, assignment INTEGER NOT NULL,
                kind TEXT NOT NULL, ordinal INTEGER NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY (job_id, assignment, kind, ordinal)) WITHOUT ROWID""")
            db.execute("CREATE INDEX IF NOT EXISTS rtl_results_page ON rtl_job_results "
                       "(job_id, kind, assignment, ordinal)")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def put(self, job_id, assignments):
        """Replace each assignment atomically, including empty results."""
        with closing(self._connect()) as db, db:
            for index, result in assignments:
                db.execute("DELETE FROM rtl_job_results WHERE job_id=? AND assignment=?", (job_id, index))
                db.executemany("INSERT INTO rtl_job_results VALUES(?,?,?,?,?)",
                    ((job_id, index, kind, ordinal, json.dumps(item, ensure_ascii=False, separators=(",", ":")))
                     for kind in ("proposals", "unresolved")
                     for ordinal, item in enumerate(result[kind])))
        self._invalidate(job_id)

    def _invalidate(self, job_id):
        with self._lock:
            for kind in ("proposals", "unresolved"):
                self._counts.pop((job_id, kind), None)

    def count(self, job_id, kind):
        self._kind(kind)
        key = (job_id, kind)
        with self._lock:
            if key not in self._counts:
                with closing(self._connect()) as db:
                    self._counts[key] = db.execute(
                        "SELECT count(*) FROM rtl_job_results WHERE job_id=? AND kind=?", key).fetchone()[0]
                if len(self._counts) > 128:
                    self._counts.popitem(last=False)
            self._counts.move_to_end(key)
            return self._counts[key]

    def discard_uncheckpointed(self, job_id, finished):
        """Remove results committed after the last durable job checkpoint."""
        with closing(self._connect()) as db, db:
            db.execute("CREATE TEMP TABLE finished (assignment INTEGER PRIMARY KEY)")
            db.executemany("INSERT INTO finished VALUES(?)", ((i,) for i in finished))
            db.execute("DELETE FROM rtl_job_results WHERE job_id=? AND assignment>=0 "
                       "AND assignment NOT IN (SELECT assignment FROM finished)", (job_id,))
        self._invalidate(job_id)

    def page(self, job_id, kind, start, size, cursor=None):
        self._kind(kind)
        if start < 0 or not 1 <= size <= 100:
            raise ValueError("invalid result page")
        position = None
        if cursor is not None:
            try:
                if len(cursor) > 512:
                    raise ValueError()
                value = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
                if (not isinstance(value, list) or len(value) != 4 or value[:2] != [job_id, kind]
                        or any(type(n) is not int or not -1 <= n < 2**63 for n in value[2:])):
                    raise ValueError()
                position = value[2:]
            except (ValueError, TypeError, UnicodeError) as exc:
                raise ValueError("invalid result cursor") from exc
        with closing(self._connect()) as db:
            if position is None:
                rows = db.execute("SELECT assignment,ordinal,payload FROM rtl_job_results "
                    "WHERE job_id=? AND kind=? ORDER BY assignment,ordinal LIMIT ? OFFSET ?",
                    (job_id, kind, size + 1, start)).fetchall()
            else:
                rows = db.execute("SELECT assignment,ordinal,payload FROM rtl_job_results "
                    "WHERE job_id=? AND kind=? AND (assignment,ordinal) > (?,?) "
                    "ORDER BY assignment,ordinal LIMIT ?", (job_id, kind, *position, size + 1)).fetchall()
        next_cursor = None
        if len(rows) > size:
            last = rows[size - 1]
            next_cursor = base64.urlsafe_b64encode(
                json.dumps([job_id, kind, last[0], last[1]], separators=(",", ":")).encode()).decode()
        return {"items": [json.loads(row[2]) for row in rows[:size]],
                "total": self.count(job_id, kind), "start": start, "nextCursor": next_cursor}

    @staticmethod
    def _kind(kind):
        if kind not in ("proposals", "unresolved"):
            raise ValueError("invalid result kind")
