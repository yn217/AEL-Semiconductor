"""Measure SEC-007 intake/check/persist on synthetic FIFO-style groups. Synthetic data; no threshold is set until approved."""
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit import test_requirement_atoms_ext as fx  # noqa: E402
from requirement_atom_store import Store, intake_human_decomposition  # noqa: E402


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
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == "darwin" else 1024)

for n in (500, 1000, 2000):
    store, unresolved, findings = Store(), 0, 0
    t = time.perf_counter()
    for i in range(n):
        spec = fx.fifo_spec(groupId="G%d" % i)
        for c in spec["children"]:
            c["draftId"] = "G%d-%s" % (i, c["draftId"])
        spec["relations"] = []
        r = intake_human_decomposition(spec)
        store.record_run(r, "s1", "p1", "c1", "d%d" % i, "bench")
        unresolved += r["unresolvedCount"]
        findings += len(r["findings"])
    rss = peak_rss_mib()
    print(f"groups={n} drafts={3 * n} unresolved={unresolved} findings={findings} seconds={time.perf_counter() - t:.2f} "
          f"peak_rss_MiB={'n/a' if rss is None else f'{rss:.1f}'} (cumulative whole process)")
