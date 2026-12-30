"""SEC-001 benchmark: fixed 500/1000/2000-page fixtures; time, peak RSS, storage, per-unit time, resume reprocessing.

Measurement only. No pass thresholds are defined or approved here.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import spec_inventory as inv
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit.test_spec_inventory import make_pdf

PAGE_COUNTS = (500, 1000, 2000)


def make_fixture(path, pages):
    make_pdf(path, ["text"] * pages)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def peak_rss_bytes():
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                               "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                               "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.windll.psapi
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        ok = psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
        return c.PeakWorkingSetSize if ok else None
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def dir_bytes(path):
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())


def measure(pages):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "specs").mkdir()
        digest = make_fixture(root / "specs" / "fixture.pdf", pages)
        ledger = root / "ledger"
        t0 = time.perf_counter()
        first = inv.run(root, ("specs",), ledger_dir=ledger, max_units=pages // 2)
        t1 = time.perf_counter()
        second = inv.run(root, ("specs",), ledger_dir=ledger)
        t2 = time.perf_counter()
        doc = second["documents"][0]
        ms = sorted(u["elapsedMs"] for u in doc["units"] if "elapsedMs" in u)
        return dict(pages=pages, fixtureSha256=digest, status=doc["status"],
                    firstRunSeconds=round(t1 - t0, 3), resumeRunSeconds=round(t2 - t1, 3),
                    totalSeconds=round(t2 - t0, 3),
                    unitMsMedian=ms[len(ms) // 2], unitMsMax=ms[-1], unitMsMean=round(sum(ms) / len(ms), 3),
                    storageBytes=dir_bytes(ledger), firstRunStatus=first["documents"][0]["status"],
                    reprocessedUnitsOnResume=second["reprocessedUnits"],
                    peakRssBytesCumulative=peak_rss_bytes())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out")
    parser.add_argument("--pages", nargs="*", type=int, default=list(PAGE_COUNTS))
    args = parser.parse_args()
    report = dict(environment=dict(python=platform.python_version(), platform=platform.platform(),
                                   machine=platform.machine(), cpuCount=os.cpu_count()),
                  note="measurement only; peak RSS is the process peak so far (cumulative, ascending sizes); "
                       "no thresholds approved",
                  runs=[measure(n) for n in args.pages])
    text = json.dumps(report, indent=1)
    if args.out:
        Path(args.out).write_text(text, "utf8")
    print(text)


if __name__ == "__main__":
    main()
