"""Measure stable RTL priority ordering over pre-existing source slices."""
import argparse
import json
from itertools import chain
from pathlib import Path
import platform
import sys
from time import perf_counter
import tracemalloc
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from task_router import ContextSlice, MAX_RTL_PLAN_RANGES, prioritize_rtl_slices


def run(count):
    if not 4096 <= count <= MAX_RTL_PLAN_RANGES:
        raise ValueError("count outside compact ordering range")
    refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i:08d}", i * 10, (i + 1) * 10, "a" * 64)
                 for i in range(count))
    split = count // 2
    known = {"ART-RTL": [(split * 10, count * 10)]}

    def reference():
        linked, remaining = [], []
        for item in refs:
            (linked if item.start_byte >= split * 10 else remaining).append(item)
        return tuple(chain(linked, remaining))

    results = {}
    for name, build in (("referenceLists", reference), ("positionIndex", lambda:
                         prioritize_rtl_slices(SimpleNamespace(), refs, [], known_spans=known))):
        tracemalloc.start()
        start = perf_counter()
        ordered = build()
        elapsed = (perf_counter() - start) * 1000
        retained, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert len(ordered) == count and ordered[0] == refs[split] and ordered[-1] == refs[split - 1]
        results[name] = dict(buildMs=elapsed, retainedBytes=retained, peakBytes=peak)
        del ordered
    return dict(count=count, python=platform.python_version(), platform=platform.platform(),
                scope="Existing slice storage excluded; timing includes tracemalloc overhead.", results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100000)
    print(json.dumps(run(parser.parse_args().count), indent=2))
