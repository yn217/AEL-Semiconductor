"""Opt-in synthetic SEC-036 obligation/index benchmark. No project files are modified."""
import argparse
import json
import platform
import math
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path

from ai_task_planner import digest

VERSION = "SEC036-INDEX-2"
ELEMENTS = 17
PERSPECTIVES = 30
PASSES = 3


def expected_status(ordinal, seed):
    return int(((ordinal * 1103515245 + seed * 12345) & 0x7fffffff) % 11 < 8)


def coordinates(ordinal):
    """Stable surrogate mapping for page, source element, perspective and pass."""
    q, pass_id = divmod(ordinal, PASSES)
    q, perspective = divmod(q, PERSPECTIVES)
    page, element = divmod(q, ELEMENTS)
    return page, element, perspective, pass_id


def run(path, pages, seed=17, batch=5000, interrupt_at=None):
    if (type(pages) is not int or pages not in (10, 50, 100, 500, 1000, 2000)
            or type(batch) is not int or not 1 <= batch <= 20000 or type(seed) is not int):
        raise ValueError("invalid benchmark size")
    count = pages * ELEMENTS * PERSPECTIVES * PASSES
    manifest = dict(version=VERSION, pages=pages, seed=seed, elements=ELEMENTS,
                    perspectives=PERSPECTIVES, passes=PASSES, expected=count)
    identity = digest(manifest)
    db = sqlite3.connect(path)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS meta(id TEXT PRIMARY KEY, cursor INTEGER NOT NULL, processed_count INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS obligations(id INTEGER PRIMARY KEY, page INTEGER, element INTEGER, perspective INTEGER,
        pass INTEGER, processed INTEGER NOT NULL, revision INTEGER NOT NULL DEFAULT 0);
      CREATE INDEX IF NOT EXISTS obligation_state ON obligations(processed,page,id);
      CREATE INDEX IF NOT EXISTS obligation_page ON obligations(page,processed,id);
    """)
    start = time.perf_counter()
    try:
        row = db.execute("SELECT id,cursor,processed_count FROM meta").fetchone()
        if row and row[0] != identity: raise ValueError("benchmark manifest mismatch")
        if not row:
            with db: db.execute("INSERT INTO meta VALUES (?,0,0)", (identity,))
        cursor = row[1] if row else 0
        processed_count = row[2] if row else 0
        resumed_from = cursor
        recovery_start = time.perf_counter()
        if row:
            n, low, high, processed = db.execute(
                "SELECT COUNT(*),MIN(id),MAX(id),COALESCE(SUM(processed),0) FROM obligations").fetchone()
            if not 0 <= cursor <= count or n != cursor or processed != processed_count or (
                    cursor and (low != 0 or high != cursor - 1)):
                raise ValueError("checkpoint does not match stored obligations")
            # Counts alone cannot detect swapped statuses or damaged coordinates.
            # Verify the deterministic mapping in SQLite without materializing rows.
            invalid = db.execute("""
                SELECT 1 FROM obligations WHERE
                  page IS NOT (id / ?) OR element IS NOT ((id / ?) % ?) OR
                  perspective IS NOT ((id / ?) % ?) OR pass IS NOT (id % ?) OR
                  processed IS NOT ((((id * 1103515245 + ?) & 2147483647) % 11) < 8)
                LIMIT 1
            """, (ELEMENTS * PERSPECTIVES * PASSES, PERSPECTIVES * PASSES, ELEMENTS,
                  PASSES, PERSPECTIVES, PASSES, (seed * 12345) & 0x7fffffff)).fetchone()
            if invalid:
                raise ValueError("checkpoint obligation content mismatch")
        recovery_ms = (time.perf_counter() - recovery_start) * 1000 if row else None
        if db.execute("SELECT 1 FROM obligations WHERE revision<>0 LIMIT 1").fetchone():
            raise ValueError("completed benchmark database; use a fresh path")
        while cursor < count:
            end = min(count, cursor + batch)
            def records():
                nonlocal processed_count
                for i in range(cursor, end):
                    status = expected_status(i, seed)
                    processed_count += status
                    yield (i, *coordinates(i), status)
            with db:
                db.executemany("INSERT INTO obligations(id,page,element,perspective,pass,processed) VALUES (?,?,?,?,?,?)", records())
                db.execute("UPDATE meta SET cursor=?,processed_count=? WHERE id=?", (end, processed_count, identity))
            cursor = end
            if interrupt_at is not None and cursor >= interrupt_at:
                return dict(manifest=manifest, digest=identity, cursor=cursor, state="CHECKPOINTED")
        ingest_ms = (time.perf_counter() - start) * 1000
        start = time.perf_counter()
        actual = db.execute("SELECT COUNT(*),SUM(processed) FROM obligations").fetchone()
        aggregate_ms = (time.perf_counter() - start) * 1000
        oracle = sum(expected_status(i, seed) for i in range(count))
        if actual != (count, oracle) or processed_count != oracle:
            raise ValueError("aggregate differs from oracle")
        start = time.perf_counter()
        with db:
            changed = db.execute("UPDATE obligations SET processed=0,revision=1 WHERE page=0 AND processed=1").rowcount
            db.execute("UPDATE meta SET processed_count=processed_count-? WHERE id=?", (changed, identity))
        delta_ms = (time.perf_counter() - start) * 1000
        start = time.perf_counter()
        after = db.execute("SELECT SUM(processed) FROM obligations").fetchone()[0]
        rebuild_ms = (time.perf_counter() - start) * 1000
        stored = db.execute("SELECT processed_count FROM meta WHERE id=?", (identity,)).fetchone()[0]
        if after != oracle - changed or stored != after: raise ValueError("incremental count differs from oracle")
        plan = db.execute("EXPLAIN QUERY PLAN SELECT id FROM obligations WHERE processed=0 ORDER BY page,id LIMIT 100").fetchall()
        return dict(manifest=manifest, digest=identity, state="MEASURED", correctness="PASS",
                    ingestMs=round(ingest_ms, 2), resumedFrom=resumed_from, aggregateMs=round(aggregate_ms, 2),
                    deltaMs=round(delta_ms, 2), rebuildMs=round(rebuild_ms, 2),
                    recoveryMs=round(recovery_ms, 2) if recovery_ms is not None else None,
                    processedBefore=oracle, processedAfter=after, changed=changed,
                    queryPlan=[p[3] for p in plan], python=platform.python_version(), os=platform.platform(),
                    sqlite=sqlite3.sqlite_version, cacheState="UNCONTROLLED", sampleCount=1,
                    databaseBytes=Path(path).stat().st_size)
    finally:
        db.close()


def peak_rss_bytes():
    """Process lifetime high-water RSS where the platform exposes it."""
    if platform.system() == "Windows":
        import ctypes
        from ctypes import wintypes

        class MemoryCounters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                    "PagefileUsage", "PeakPagefileUsage")]

        try:
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            counters = MemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return int(counters.PeakWorkingSetSize)
        except (AttributeError, OSError):
            pass
        return None
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if platform.system() == "Darwin" else value * 1024)
    except (ImportError, AttributeError):
        return None


def measure(pages, seed=17, batch=5000, samples=1):
    if type(samples) is not int or not 1 <= samples <= 30:
        raise ValueError("samples must be between 1 and 30")
    results = []
    with tempfile.TemporaryDirectory(prefix="sael-sec036-") as directory:
        for i in range(samples):
            wall, cpu = time.perf_counter(), time.process_time()
            try:
                result = run(Path(directory) / f"sample-{i}.sqlite3", pages, seed, batch)
            except (ValueError, OSError, sqlite3.Error) as exc:
                result = dict(state="FAILED", error=type(exc).__name__ + ": " + str(exc))
            result.update(wallMs=round((time.perf_counter() - wall) * 1000, 2),
                          cpuMs=round((time.process_time() - cpu) * 1000, 2),
                          processPeakRssBytes=peak_rss_bytes())
            results.append(result)
    times = sorted(r["wallMs"] for r in results if r["state"] == "MEASURED")
    def percentile(p):
        return times[max(0, math.ceil(p * len(times)) - 1)] if times else None
    complete = len(times) == samples
    observed = dict(p50=percentile(.5), p95=percentile(.95), p99=percentile(.99),
                                      max=max(times) if times else None,
                                      mean=round(statistics.mean(times), 2) if times else None)
    return dict(samples=results, sampleCount=samples, failedCount=samples - len(times),
                state='MEASURED' if complete else 'INCOMPLETE',
                wallMs=observed if complete else dict.fromkeys(observed), successfulWallMs=observed,
                percentileMethod="nearest-rank; successful runs only",
                environment=dict(platform=platform.platform(), machine=platform.machine(),
                                 processor=platform.processor(), python=platform.python_version(),
                                 sqlite=sqlite3.sqlite_version),
                cacheState="UNCONTROLLED", rssScope="process lifetime high-water",
                note="Small sample percentiles have limited statistical meaning.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pages", type=int, choices=(10, 50, 100, 500, 1000, 2000), default=10)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--batch", type=int, default=5000)
    p.add_argument("--samples", type=int, default=1)
    args = p.parse_args()
    report = measure(args.pages, args.seed, args.batch, args.samples)
    print(json.dumps(report, indent=2))
    if report["failedCount"]:
        raise SystemExit(1)
