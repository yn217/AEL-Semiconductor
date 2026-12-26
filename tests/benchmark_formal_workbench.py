"""Synthetic SEC-023 conversion and incremental solver benchmark, run directly."""
import json
import os
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from formal_solver import _solve_many
from formal_obligations import op, query


def rss_bytes():
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (n, ctypes.c_size_t) for n in ("peak", "working", "quotaPeakPaged", "quotaPaged",
                "quotaPeakNonPaged", "quotaNonPaged", "pagefile", "peakPagefile")]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return c.peak
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def run(pages):
    start = time.perf_counter()
    types = {f"s{i}": {"kind": "bool"} for i in range(64)}
    queries = [query("IMPLICATION", dict(a=dict(op="var", name=f"s{i%64}"),
                b=op("not", dict(op="var", name=f"s{(i+1)%64}")))) for i in range(pages)]
    converted = time.perf_counter()
    times, status = [], {}
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "bench.sqlite3"
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE results (id INTEGER PRIMARY KEY, body TEXT)")
        for offset in range(0, pages, 64):
            batch = _solve_many(dict(types=types, assumptions=[], timeoutMs=1000, queries=queries[offset:offset+64]))
            for i, result in enumerate(batch["items"], offset):
                times.append(result.get("elapsedMs", 0))
                status[result["result"]] = status.get(result["result"], 0) + 1
                db.execute("INSERT INTO results VALUES (?,?)", (i, json.dumps(result)))
        db.commit()
        solved = time.perf_counter()
        t = time.perf_counter()
        db.execute("SELECT * FROM results WHERE id>=? ORDER BY id LIMIT 50", (pages//2,)).fetchall()
        page_ms = (time.perf_counter()-t)*1000
        db.close()
        size = path.stat().st_size
    times.sort()
    return dict(pages=pages, obligations=pages, conversionMs=round((converted-start)*1000),
                solveAndStoreMs=round((solved-converted)*1000), solverP50Ms=statistics.median(times),
                solverP95Ms=times[min(len(times)-1, int(len(times)*.95))], status=status,
                timeoutRate=status.get("TIMEOUT", 0)/pages, peakRssBytes=rss_bytes(),
                storageBytes=size, pageQueryMs=round(page_ms, 3))


if __name__ == "__main__":
    for n in (500, 1000, 2000):
        print(json.dumps(run(n)), flush=True)
