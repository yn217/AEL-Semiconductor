"""Disk-backed, idempotent storage for validated RTL assignment results."""
import json
import sqlite3
from contextlib import closing


class RtlResultStore:
    def __init__(self, path):
        self.path = path
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS rtl_job_results (
                job_id TEXT NOT NULL, assignment INTEGER NOT NULL,
                kind TEXT NOT NULL, ordinal INTEGER NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY (job_id, assignment, kind, ordinal)) WITHOUT ROWID""")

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

    def count(self, job_id, kind):
        self._kind(kind)
        with closing(self._connect()) as db:
            return db.execute("SELECT count(*) FROM rtl_job_results WHERE job_id=? AND kind=?",
                              (job_id, kind)).fetchone()[0]

    def discard_uncheckpointed(self, job_id, finished):
        """Remove results committed after the last durable job checkpoint."""
        with closing(self._connect()) as db, db:
            db.execute("CREATE TEMP TABLE finished (assignment INTEGER PRIMARY KEY)")
            db.executemany("INSERT INTO finished VALUES(?)", ((i,) for i in finished))
            db.execute("DELETE FROM rtl_job_results WHERE job_id=? AND assignment>=0 "
                       "AND assignment NOT IN (SELECT assignment FROM finished)", (job_id,))

    def page(self, job_id, kind, start, size):
        self._kind(kind)
        if start < 0 or not 1 <= size <= 100:
            raise ValueError("invalid result page")
        with closing(self._connect()) as db:
            rows = db.execute("SELECT payload FROM rtl_job_results WHERE job_id=? AND kind=? "
                              "ORDER BY assignment,ordinal LIMIT ? OFFSET ?",
                              (job_id, kind, size, start)).fetchall()
            total = db.execute("SELECT count(*) FROM rtl_job_results WHERE job_id=? AND kind=?",
                               (job_id, kind)).fetchone()[0]
        return {"items": [json.loads(row[0]) for row in rows], "total": total, "start": start}

    @staticmethod
    def _kind(kind):
        if kind not in ("proposals", "unresolved"):
            raise ValueError("invalid result kind")
