"""Measure source cache initialization memory without reading project files."""
import argparse
import gc
import json
from pathlib import Path
import sys
import threading
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source


def measure(count, eager):
    gc.collect()
    tracemalloc.start()
    try:
        sources = []
        for _ in range(count):
            source = Source.__new__(Source)
            source._init_caches()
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
    print(json.dumps(dict(sources=args.sources, eagerMiB=measure(args.sources, True),
                          lazyMiB=measure(args.sources, False),
                          scope="Synthetic cache initialization only; excludes source indices and file data"), indent=2))
