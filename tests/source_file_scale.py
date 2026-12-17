"""Measure indexing and random source windows on a caller-supplied UTF-8 file.

The file is read only. No source text or path is included in the report.
"""
import argparse
import json
from pathlib import Path
import platform
import random
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import PAGE, Source, open_source
from workbench_scale import summarize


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
    timings = []
    for first in starts:
        start = perf_counter()
        rows = restored.read(first, PAGE)
        timings.append((perf_counter() - start) * 1000)
        if rows != source.read(first, PAGE):
            raise AssertionError("Restored index returned different source lines")
    return dict(platform=platform.platform(), python=platform.python_version(),
                sourceBytes=source.stamp[2], lines=source.lines, indexBytes=len(packed),
                indexMs=round(index_ms, 2), restoreMs=round(restore_ms, 2),
                windows=summarize(timings),
                scope="Local file index and source windows; OS cache, HTTP and browser excluded")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    print(json.dumps(measure(args.file, args.samples), indent=2))
