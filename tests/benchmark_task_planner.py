"""Synthetic 500/1000/2000-page planning benchmark (no AI/API). Sizes are assumptions, not measurements of real specs.

Each size runs in its own subprocess so peak RSS (process peak working set) is not inflated by earlier sizes."""
from pathlib import Path
import platform
import subprocess
import sys
import time
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_task_planner as P

TOKENS_PER_PAGE, GROUP_TOKENS, PERSPECTIVES = 800, 1000, 6
TABLE_PERIOD, TABLE_ROWS = 20, 8


def peak_rss_bytes():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return None
        return counters.PeakWorkingSetSize
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def fixture(pages):
    """Mixed elements: every 20th group starts an 8-row table (header + footnote context), the rest are paragraphs."""
    groups = pages * TOKENS_PER_PAGE // GROUP_TOKENS
    occurrences, tables = [], {}
    for i in range(groups):
        o = dict(occurrenceId=f"OCC-{i:06d}", order=i, tokens=GROUP_TOKENS)
        slot = i % TABLE_PERIOD
        if 1 <= slot <= TABLE_ROWS:
            table = f"T{i // TABLE_PERIOD:05d}"
            o.update(elementType="TABLE_ROW", unitId=table)
            tables.setdefault(table, dict(headerOccurrenceId=f"HDR-{table}", footnoteOccurrenceIds=[f"FN-{table}"]))
        else:
            o.update(elementType="PARAGRAPH")
            if i % 7 == 0:
                o["requires"] = [dict(occurrenceId="OCC-DEF", reason="TERMS", required=True)]
        occurrences.append(o)
    occurrences.append(dict(occurrenceId="OCC-DEF", order=groups, tokens=400, groupId="G-DEF"))
    for n, table in enumerate(sorted(tables)):
        occurrences.append(dict(occurrenceId=f"HDR-{table}", order=groups + 1 + 2 * n, tokens=150, groupId=f"G-HDR-{table}"))
        occurrences.append(dict(occurrenceId=f"FN-{table}", order=groups + 2 + 2 * n, tokens=100, groupId=f"G-FN-{table}"))
    obligations = [dict(occurrenceId=f"OCC-{i:06d}", perspectiveId=f"PER-{p}", revision=1)
                   for i in range(groups) for p in range(PERSPECTIVES)]
    return dict(scopeId="COV-BENCH", occurrences=occurrences, obligations=obligations, tables=tables,
                model=dict(contextLimit=32000, outputLimit=8000))


def run_one(pages):
    inputs = fixture(pages)
    tracemalloc.start()
    start = time.perf_counter()
    plan = P.plan_tasks(inputs)
    planned = time.perf_counter() - start
    findings = P.check_assignment(plan)
    total = time.perf_counter() - start
    heap = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    s = plan["summary"]
    rss = peak_rss_bytes()
    print(f"pages={pages} obligations={s['obligationCount']} tasks={s['taskCount']} blocked={s['blockedCount']} "
          f"plan_s={planned:.2f} check_total_s={total:.2f} py_heap_peak_MiB={heap / 2**20:.1f} "
          f"peak_rss_MiB={'n/a' if rss is None else f'{rss / 2**20:.1f}'} "
          f"in_tokens={s['primaryTokensEstimate'] + s['supplementaryTokensEstimate']} "
          f"out_tokens={s['outputTokensReserve']} findings={len(findings)}", flush=True)
    return len(findings)


def main():
    if len(sys.argv) > 1:
        sys.exit(1 if run_one(int(sys.argv[1])) else 0)
    print(f"python {platform.python_version()} {platform.platform()} (peak_rss = process peak working set incl. fixture; "
          f"py_heap = tracemalloc, which slows planning)")
    for pages in (500, 1000, 2000):
        if subprocess.call([sys.executable, __file__, str(pages)]):
            sys.exit(1)


if __name__ == "__main__":
    main()
