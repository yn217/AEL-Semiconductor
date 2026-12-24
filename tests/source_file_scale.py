"""Measure indexing and random source windows on a caller-supplied UTF-8 file.

The file is read only. No source text or path is included in the report.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import random
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import PAGE, Source, open_source
from workbench_scale import summarize


def line_hash_oracle(source, starts, size=PAGE):
    """Independently scan requested lines, retaining hashes instead of source text."""
    starts = tuple(starts)
    if not 1 <= size <= PAGE or any(not 1 <= first <= source.lines for first in starts):
        raise ValueError('Invalid oracle window')
    wanted = {line for first in starts for line in range(first, min(source.lines + 1, first + size))}
    last = max(wanted, default=0)
    hashes = {}
    with source.path.open('rb') as stream:
        source.check(stream)
        line, ended_with_newline = 0, True
        while line < last:
            raw = stream.readline(1024 * 1024 + 1)
            if not raw:
                if ended_with_newline and line + 1 == source.lines and line + 1 in wanted:
                    hashes[line + 1] = sha256(b'').digest()
                break
            if len(raw) > 1024 * 1024:
                raise ValueError('Oracle line exceeds 1 MiB')
            line += 1
            ended_with_newline = raw.endswith(b'\n')
            if line in wanted:
                hashes[line] = sha256(raw.removesuffix(b'\n').removesuffix(b'\r')).digest()
        source.check(stream)
    if hashes.keys() != wanted:
        raise AssertionError('Oracle source line count differs')
    return hashes


def measure(path, samples=30):
    if not 1 <= samples <= 1000:
        raise ValueError("samples must be 1..1000")
    path = Path(path).resolve(strict=True)
    start = perf_counter()
    source = open_source(path)
    index_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    packed = source.pack_index()
    restored = Source.__new__(Source)
    restored._init_caches()
    restored.path, restored.stamp, restored.lines = path, source.stamp, source.lines
    restored.hash, restored.lf_hash = source.hash, source.lf_hash
    restored.unpack_index(packed)
    restore_ms = (perf_counter() - start) * 1000
    rng = random.Random(42)
    starts = [rng.randint(1, max(1, source.lines - PAGE + 1)) for _ in range(samples)]
    starts[-1] = max(1, source.lines - PAGE + 1)
    oracle = line_hash_oracle(source, starts)
    timings = []
    for first in starts:
        start = perf_counter()
        rows = restored.read(first, PAGE)
        timings.append((perf_counter() - start) * 1000)
        expected_count = min(PAGE, source.lines - first + 1)
        if len(rows) != expected_count or any(sha256(row.encode('utf8')).digest() != oracle[first + i]
                                              for i, row in enumerate(rows)):
            raise AssertionError("Restored index returned different source lines")
    return dict(platform=platform.platform(), python=platform.python_version(),
                sourceBytes=source.stamp[2], lines=source.lines, indexBytes=len(packed),
                indexMs=round(index_ms, 2), restoreMs=round(restore_ms, 2),
                windows=summarize(timings, correctness_verified=True),
                scope="Local file index and source windows; OS cache, HTTP and browser excluded")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    print(json.dumps(measure(args.file, args.samples), indent=2))
