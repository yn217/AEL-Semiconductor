"""Measure source cache initialization memory without reading project files."""
import argparse
from array import array
import gc
import json
from pathlib import Path
import sys
import threading
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source


class DynamicSource:
    pass


def measure(count, eager=False, slotted=True):
    gc.collect()
    tracemalloc.start()
    try:
        sources = []
        for _ in range(count):
            if slotted:
                source = Source.__new__(Source)
                source._init_caches()
            else:
                source = DynamicSource()
                source._preview_bytes = 0
            source.path = source.stamp = None
            source.lines, source.hash, source.lf_hash = 1, "", ""
            source.offsets, source._checkpoints = array("Q", [0]), ()
            if eager:
                source._cache_lock = threading.Lock()
                source._search_slots = threading.BoundedSemaphore(2)
            sources.append(source)
        return round(tracemalloc.get_traced_memory()[0] / 1024 / 1024, 3)
    finally:
        tracemalloc.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=int, default=20000)
    args = parser.parse_args()
    if args.sources < 1:
        parser.error("sources must be positive")
    print(json.dumps(dict(sources=args.sources, dynamicLazyMiB=measure(args.sources, slotted=False),
                          slottedLazyMiB=measure(args.sources), eagerMiB=measure(args.sources, eager=True),
                          scope="Synthetic empty source objects; excludes file data and nonempty indices"), indent=2))
