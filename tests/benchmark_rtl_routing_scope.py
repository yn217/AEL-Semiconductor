"""Opt-in memory and lookup benchmark for RTL routing membership."""
import argparse
import json
from pathlib import Path
import platform
import sys
from time import perf_counter
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from task_router import PackedHeavyRanges, MAX_RTL_PLAN_RANGES


def run(count):
    if not 1 <= count <= MAX_RTL_PLAN_RANGES:
        raise ValueError("count exceeds RTL plan limits")

    def keys():
        return (("ART-RTL", f"RTL-1-{i:08d}") for i in range(count))

    results = {}
    for name, factory in (("frozenset", frozenset), ("packed", PackedHeavyRanges)):
        tracemalloc.start()
        start = perf_counter()
        scope = factory(keys())
        build_ms = (perf_counter() - start) * 1000
        retained, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        start = perf_counter()
        hits = sum(key in scope for key in keys())
        lookup_ms = (perf_counter() - start) * 1000
        assert hits == count
        results[name] = dict(buildMs=build_ms, retainedBytes=retained, peakBytes=peak,
                             lookupMs=lookup_ms)
        del scope
    return dict(count=count, python=platform.python_version(), platform=platform.platform(),
                scope="Generated dense IDs; build timing includes tracemalloc overhead.",
                results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100000)
    print(json.dumps(run(parser.parse_args().count), indent=2))
