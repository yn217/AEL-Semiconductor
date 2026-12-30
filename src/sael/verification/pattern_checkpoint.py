"""Local, bounded checkpoints for verification-pattern generation jobs."""
from contextlib import closing, nullcontext
import hashlib
import json
import sqlite3
import time
import zlib

MAX_BYTES = 16 * 1024 * 1024


def _pack(value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf8")
    if len(raw) > MAX_BYTES:
        raise ValueError("Pattern checkpoint exceeds storage limit")
    return hashlib.sha256(raw).digest() + zlib.compress(raw, 1)


def _unpack(blob):
    if not isinstance(blob, bytes) or len(blob) < 33 or len(blob) > MAX_BYTES + 65536:
        raise ValueError("Invalid pattern checkpoint")
    decoder = zlib.decompressobj()
    raw = decoder.decompress(blob[32:], MAX_BYTES + 1)
    if (len(raw) > MAX_BYTES or not decoder.eof or decoder.unused_data
            or hashlib.sha256(raw).digest() != blob[:32]):
        raise ValueError("Invalid pattern checkpoint checksum")
    return json.loads(raw)


class PatternCheckpoints:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path, timeout=15)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS pattern_jobs(
                job_id TEXT PRIMARY KEY, updated REAL NOT NULL,
                summary TEXT NOT NULL, inputs BLOB NOT NULL, progress BLOB NOT NULL)""")

    def save(self, job_id, summary, progress, inputs=None, *, connection=None):
        summary = dict(summary, _resumable=(summary.get("state") == "canceled" or
                       (summary.get("state") == "completed" and bool(progress.get("failed")))))
        summary = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
        progress = _pack(progress)
        inputs = _pack(inputs) if inputs is not None else None
        with (nullcontext(connection) if connection is not None else
              closing(sqlite3.connect(self.path, timeout=15))) as db, (nullcontext() if connection is not None else db):
            if inputs is not None:
                db.execute("INSERT OR REPLACE INTO pattern_jobs VALUES(?,?,?,?,?)",
                           (job_id, time.time(), summary, inputs, progress))
            else:
                changed = db.execute("UPDATE pattern_jobs SET updated=?,summary=?,progress=? WHERE job_id=?",
                                     (time.time(), summary, progress, job_id)).rowcount
                if changed != 1:
                    raise ValueError("Pattern checkpoint is missing")
            rows = db.execute("SELECT job_id,summary FROM pattern_jobs ORDER BY updated DESC").fetchall()
            excess = len(rows) - 32
            for old_id, encoded in reversed(rows):
                if excess <= 0:
                    break
                # Canceled jobs retain their frozen inputs and are resumable.
                # Evicting one here makes the advertised resume action fail after
                # a restart, even though the in-memory job is still available.
                old = json.loads(encoded)
                resumable = old.get("_resumable")
                if resumable is None and old.get("state") == "completed":
                    # Older checkpoints did not record the retention flag.
                    blob = db.execute("SELECT progress FROM pattern_jobs WHERE job_id=?", (old_id,)).fetchone()[0]
                    resumable = bool(_unpack(blob).get("failed"))
                if old.get("state") not in {"queued", "running", "canceled"} and not resumable:
                    db.execute("DELETE FROM pattern_jobs WHERE job_id=?", (old_id,))
                    excess -= 1

    def summaries(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            result = []
            for key, summary in db.execute("SELECT job_id,summary FROM pattern_jobs ORDER BY updated"):
                try:
                    value = json.loads(summary)
                    if (value.get("jobId") == key and all(isinstance(value.get(k), str)
                            for k in ("taskId", "snapshotId", "profileId", "state", "message"))
                            and all(type(value.get(k)) is int for k in ("completedUnits", "totalUnits"))):
                        result.append((key, value))
                except (ValueError, AttributeError):
                    continue
            return result

    def load(self, job_id):
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            row = db.execute("SELECT inputs,progress FROM pattern_jobs WHERE job_id=?", (job_id,)).fetchone()
        if row is None:
            raise ValueError("Pattern checkpoint is missing")
        return _unpack(row[0]), _unpack(row[1])
