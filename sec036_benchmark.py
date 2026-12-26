"""Opt-in synthetic SEC-036 obligation/index benchmark. No project files are modified."""
import argparse
import json
import platform
import sqlite3
import tempfile
import time
from pathlib import Path

from ai_task_planner import digest

VERSION = "SEC036-INDEX-1"
ELEMENTS = 17
PERSPECTIVES = 30
PASSES = 3


def expected_status(ordinal, seed):
    return int(((ordinal * 1103515245 + seed * 12345) & 0x7fffffff) % 11 < 8)


def run(path, pages, seed=17, batch=5000, interrupt_at=None):
    if pages not in (10, 50, 100, 500, 1000, 2000) or not 1 <= batch <= 20000:
        raise ValueError("invalid benchmark size")
    count = pages * ELEMENTS * PERSPECTIVES * PASSES
    manifest = dict(version=VERSION, pages=pages, seed=seed, elements=ELEMENTS,
                    perspectives=PERSPECTIVES, passes=PASSES, expected=count)
    identity = digest(manifest)
    db = sqlite3.connect(path)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS meta(id TEXT PRIMARY KEY, cursor INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS obligations(id INTEGER PRIMARY KEY, page INTEGER, perspective INTEGER,
        pass INTEGER, processed INTEGER NOT NULL, revision INTEGER NOT NULL DEFAULT 0);
      CREATE INDEX IF NOT EXISTS obligation_state ON obligations(processed,page,id);
    """)
    start = time.perf_counter()
    try:
        row = db.execute("SELECT id,cursor FROM meta").fetchone()
        if row and row[0] != identity: raise ValueError("benchmark manifest mismatch")
        if not row:
            with db: db.execute("INSERT INTO meta VALUES (?,0)", (identity,))
        cursor = row[1] if row else 0
        resumed_from = cursor
        if db.execute("SELECT 1 FROM obligations WHERE revision<>0 LIMIT 1").fetchone():
            raise ValueError("completed benchmark database; use a fresh path")
        while cursor < count:
            end = min(count, cursor + batch)
            def records():
                for i in range(cursor, end):
                    yield (i, i // (ELEMENTS * PERSPECTIVES * PASSES), (i // PASSES) % PERSPECTIVES,
                           i % PASSES, expected_status(i, seed))
            with db:
                db.executemany("INSERT INTO obligations(id,page,perspective,pass,processed) VALUES (?,?,?,?,?)", records())
                db.execute("UPDATE meta SET cursor=? WHERE id=?", (end, identity))
            cursor = end
            if interrupt_at is not None and cursor >= interrupt_at:
                return dict(manifest=manifest, digest=identity, cursor=cursor, state="CHECKPOINTED")
        ingest_ms = (time.perf_counter() - start) * 1000
        start = time.perf_counter()
        actual = db.execute("SELECT COUNT(*),SUM(processed) FROM obligations").fetchone()
        aggregate_ms = (time.perf_counter() - start) * 1000
        oracle = sum(expected_status(i, seed) for i in range(count))
        if actual != (count, oracle): raise ValueError("aggregate differs from oracle")
        start = time.perf_counter()
        with db:
            changed = db.execute("UPDATE obligations SET processed=0,revision=1 WHERE page=0 AND processed=1").rowcount
        after = db.execute("SELECT SUM(processed) FROM obligations").fetchone()[0]
        delta_ms = (time.perf_counter() - start) * 1000
        if after != oracle - changed: raise ValueError("incremental count differs from oracle")
        plan = db.execute("EXPLAIN QUERY PLAN SELECT id FROM obligations WHERE processed=0 ORDER BY page,id LIMIT 100").fetchall()
        return dict(manifest=manifest, digest=identity, state="MEASURED", correctness="PASS",
                    ingestMs=round(ingest_ms, 2), resumedFrom=resumed_from, aggregateMs=round(aggregate_ms, 2),
                    deltaAndAggregateMs=round(delta_ms, 2), processedBefore=oracle, changed=changed,
                    queryPlan=[p[3] for p in plan], python=platform.python_version(), os=platform.platform(),
                    sqlite=sqlite3.sqlite_version, cacheState="UNCONTROLLED", sampleCount=1,
                    databaseBytes=Path(path).stat().st_size)
    finally:
        db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pages", type=int, choices=(10, 50, 100, 500, 1000, 2000), default=10)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--batch", type=int, default=5000)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="sael-sec036-") as directory:
        print(json.dumps(run(Path(directory) / "benchmark.sqlite3", args.pages, args.seed, args.batch), indent=2))
