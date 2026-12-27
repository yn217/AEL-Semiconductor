"""Measure SEC-002 decomposition on fixed 500/1000/2000-page synthetic PDFs (time, peak RSS, elements, unparsed, resume)."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import document_structure as ds
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit.test_document_structure import make_pdf


def peak_rss_bytes():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
        return counters.PeakWorkingSetSize
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def fixture_pages(count):
    pages = []
    for n in range(1, count + 1):
        if n % 50 == 0:
            pages.append(None)
        else:
            pages.append(f"Page {n} Reset blocks write {n % 7}")
    return pages


def run(count):
    with TemporaryDirectory() as tmp:
        pdf = Path(tmp) / f"fixture-{count}.pdf"
        make_pdf(pdf, fixture_pages(count))
        out = Path(tmp) / "units"
        result = dict(pages=count, fixtureSha256=hashlib.sha256(pdf.read_bytes()).hexdigest())
        start = time.perf_counter()
        m = ds.decompose(pdf, expected_units=count, out_dir=out)
        result.update(seconds=round(time.perf_counter() - start, 3), peakRssBytes=peak_rss_bytes(),
                      elements=len(m["elements"]), unparsedRegions=m["summary"]["unparsedRegions"],
                      coldResume=m["resume"], missingUnits=len(m["coverage"]["missingUnits"]))
        start = time.perf_counter()
        again = ds.decompose(pdf, expected_units=count, out_dir=out)
        result.update(warmSeconds=round(time.perf_counter() - start, 3), warmResume=again["resume"])
        units = sorted((out / next(p.name for p in out.iterdir() if p.is_dir())).glob("page-*.json"))
        for unit in units[::10]:
            unit.unlink()
        partial = ds.decompose(pdf, expected_units=count, out_dir=out)
        result.update(partialResume=partial["resume"], deterministicAfterResume=(
            json.dumps(m["elements"], sort_keys=True) == json.dumps(partial["elements"], sort_keys=True)))
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=int, nargs="*", default=[500, 1000, 2000])
    parser.add_argument("--child", type=int)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(run(args.child)))
    else:
        rows = [json.loads(subprocess.run([sys.executable, __file__, "--child", str(n)], check=True,
                                          capture_output=True, text=True).stdout) for n in args.pages]
        print(json.dumps(rows, indent=2))
