"""SEC-012 benchmark on synthetic 500/1000/2000-page fixtures. No threshold is set until approved after measurement.

The oracle is independent: expected counts come from the fault-injection plan, not from output_completeness.
"""
from pathlib import Path
import json
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from output_completeness import check_output, key_id, plan_requeue_set  # noqa: E402
from output_completeness_store import OutputStore  # noqa: E402

PER_PAGE = 10
POLICY = dict(maxRetries=3, minSplitUnit=1, chunkSize=50, humanConfirmAfter=2)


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


def build(pages, drop_every=50, dup_every=70, extra=5):
    """Return (manifest, raw, oracle). Faults: every drop_every-th obligation is dropped, every dup_every-th (not
    dropped) is returned twice, `extra` unexpected keys are added."""
    scope = {"taskId": "T", "attemptId": "A"}
    n = pages * PER_PAGE
    expected = [{"sourceOccurrenceId": "P%d-%d" % (i // PER_PAGE, i % PER_PAGE), "perspectiveId": "PER-1",
                 "version": "v1", "passId": "P1"} for i in range(n)]
    lines, dropped, dups = [], 0, 0
    for i, e in enumerate(expected):
        if i % drop_every == 0:
            dropped += 1
            continue
        rec = dict(e, **scope, result="REQUIREMENTS", requirements=["r"], evidence=["loc"])
        lines.append(json.dumps(rec))
        if i % dup_every == 0:
            dups += 1
            lines.append(json.dumps(rec))
    for j in range(extra):
        lines.append(json.dumps(dict(expected[0], sourceOccurrenceId="X%d" % j, **scope, result="REQUIREMENTS",
                                     requirements=["r"], evidence=["loc"])))
    oracle = {"missing": dropped, "conflicted": dups, "unexpected": extra,
              "remaining": dropped + dups, "diagnostics": dropped + dups + extra}
    return dict(scope, expected=expected), "\n".join(lines) + "\n", oracle


def run(pages):
    manifest, text, oracle = build(pages)
    t = time.perf_counter()
    res = check_output(manifest, text, {"finishReason": "stop"})
    t_check = time.perf_counter() - t
    t = time.perf_counter()
    plan = plan_requeue_set(res, POLICY, "S", "r1")
    t_plan = time.perf_counter() - t
    with tempfile.TemporaryDirectory() as d:
        store = OutputStore(Path(d) / "o.db")
        store.save_check(manifest, text, {"finishReason": "stop"}, res, "cv1")
        store.close()
    got = {"missing": len(res["missingKeys"]), "conflicted": len(res["conflictedKeys"]),
           "unexpected": len(res["unexpectedKeys"]), "remaining": len(res["remainingKeys"]),
           "diagnostics": res["counts"]["diagnostics"]}
    return got, oracle, plan, t_check, t_plan


if __name__ == "__main__":
    for pages in (500, 1000, 2000):
        got, oracle, plan, t_check, t_plan = run(pages)
        rss = peak_rss_mib()
        print(f"pages={pages} obligations={pages * PER_PAGE} check_s={t_check:.2f} plan_s={t_plan:.2f} "
              f"diagnostics={got['diagnostics']} requeue={len(plan['requeueKeys'])} oracle_match={got == oracle} "
              f"peak_rss_MiB={'n/a' if rss is None else f'{rss:.1f}'} (cumulative whole process)")
