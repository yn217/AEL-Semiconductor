"""Compare incremental and full indexing on a disposable project copy.

Example
    python tools/benchmark_incremental_index.py PROJECT --edit-file rtl/fifo.sv --replacement revised.sv
"""
import argparse
import ctypes
import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'compat' / 'python')]

from sael.analysis.performance_scale import compare_index_models
from sael.source import model_loader


def file_digest(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def peak_process_rss_bytes():
    """Process lifetime high-water RSS, or None where unavailable."""
    if os.name == 'nt':
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in ('peakWorkingSet', 'workingSet', 'peakPagedPool',
                 'pagedPool', 'peakNonPagedPool', 'nonPagedPool', 'pagefile', 'peakPagefile')]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL('psapi', use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        return int(counters.peakWorkingSet) if psapi.GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb) else None
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(peak if sys.platform == 'darwin' else peak * 1024)
    except (ImportError, OSError, ValueError):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('--edit-file', type=Path, required=True)
    parser.add_argument('--replacement', type=Path, required=True)
    parser.add_argument('--profile')
    args = parser.parse_args()
    project = args.project.resolve()
    if not project.is_dir() or args.edit_file.is_absolute() or '..' in args.edit_file.parts:
        parser.error('project must exist and edit-file must be a relative path within it')
    original = (project / args.edit_file).resolve()
    if not original.is_relative_to(project) or not original.is_file() or not args.replacement.is_file():
        parser.error('edit-file and replacement must be existing files')
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary) / 'project'
        if copy.is_relative_to(project):
            parser.error('temporary directory must be outside the project')
        shutil.copytree(project, copy, symlinks=True,
                        ignore=shutil.ignore_patterns('.git', '.sael-cache', '.sael-workbench', '*.sqlite3*'))
        target = (copy / args.edit_file).resolve()
        if not target.is_relative_to(copy) or not target.is_file():
            parser.error('copied edit-file resolves outside the temporary project')
        before_hash = file_digest(target)
        start = time.perf_counter()
        before = model_loader.load(copy, args.profile)
        initial_ms = (time.perf_counter() - start) * 1000
        initial_peak = peak_process_rss_bytes()
        if not any(source.path.resolve() == target for source in before.sources.values()):
            parser.error('edit-file is not an indexed source in this profile')
        shutil.copyfile(args.replacement, target)
        after_hash = file_digest(target)
        if before_hash == after_hash:
            parser.error('replacement must change the file content')
        start = time.perf_counter()
        incremental = model_loader.load(copy, args.profile, previous=before, verify=True)
        incremental_ms = (time.perf_counter() - start) * 1000
        incremental_peak = peak_process_rss_bytes()
        start = time.perf_counter()
        full = model_loader.load(copy, args.profile, full=True, verify=True)
        full_ms = (time.perf_counter() - start) * 1000
        full_peak = peak_process_rss_bytes()
        comparison = compare_index_models(incremental, full)
        print(json.dumps(dict(environment=dict(os=platform.platform(), python=platform.python_version(),
                                               cpuCount=os.cpu_count()),
                              input=dict(beforeDigest=before_hash, afterDigest=after_hash),
                              elapsedMs=dict(initial=initial_ms, incremental=incremental_ms, full=full_ms),
                              peakProcessRssBytes=dict(initial=initial_peak, incremental=incremental_peak, full=full_peak),
                              memoryScope='process_lifetime_high_water',
                              comparison=comparison), indent=2))
        return 0 if comparison['contentMatch'] else 1


if __name__ == '__main__':
    sys.exit(main())
