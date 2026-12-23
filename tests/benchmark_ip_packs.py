"""Measure SEC-006 generation/aggregation on a synthetic 2000-page composite IP fixture.

Synthetic data only; thresholds are not set until approved. UI response is not measured here.
"""
from pathlib import Path
import sys
import time
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ip_perspective_packs as ipp

PAGES, ELEMENTS_PER_PAGE = 2000, 50
COMMON = [f"PER-{i:03d}" for i in range(1, 31)]
packs = ipp.load_packs()
kinds = ["fifo", "dma", "axi", "cdc", "csr", "irq"]
scopes = [{"scopeId": f"S{i}", "ipKinds": kinds[i % 6:i % 6 + 2] or kinds[:1], "profiles": ["sync"], "status": "confirmed",
           "occurrences": [f"S{i}-{j}" for j in range(PAGES * ELEMENTS_PER_PAGE // 20)]} for i in range(20)]
tracemalloc.start()
t = time.perf_counter()
n = sum(1 for _ in ipp.iter_obligations(scopes, packs, COMMON))
gen = time.perf_counter() - t
t = time.perf_counter()
total = ipp.summarize(scopes, packs, COMMON, {})["totalObligations"]
agg = time.perf_counter() - t
peak = tracemalloc.get_traced_memory()[1]
assert n == total


def peak_rss_mib():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return None
        return c.PeakWorkingSetSize / 2**20
    import resource
    kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return kb / (2**20 if sys.platform == "darwin" else 1024)


rss = peak_rss_mib()
print(f"elements={ipp.requirement_count(scopes)} obligations={n} generate_s={gen:.2f} aggregate_s={agg:.3f} "
      f"tracemalloc_peak_MiB={peak / 2**20:.1f} peak_rss_MiB={'n/a' if rss is None else f'{rss:.1f}'} "
      f"(whole process incl. interpreter; UI response not measured)")
