"""Opt-in fan-out profile: python tests/reverse_scale.py [requirements]."""
from collections import defaultdict, OrderedDict
from pathlib import Path
import sys
from threading import Lock
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from browse import BrowseIndex


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
    index = BrowseIndex.__new__(BrowseIndex)
    index.ids = [f"REQ-{i:07}" for i in range(count)]
    index.by_anchor = defaultdict(set)
    index.by_pattern = defaultdict(set)
    index.by_anchor["DENSE"] = set(index.ids), set()
    index.by_anchor["SPARSE"] = set(index.ids[:min(1000, count)]), set()
    index.reverse_cache = OrderedDict()
    index.reverse_lock = Lock()

    start = perf_counter()
    dense = index.reverse_many(["DENSE"], size=100)
    dense_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    dense_page = index.reverse_many(["DENSE"], start=100, size=100)
    cached_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    dense_deep = index.reverse_many(["DENSE"], start=max(0, count - 200), size=100)
    deep_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    cached_deep = index.reverse_many(["DENSE"], start=max(0, count - 100), size=100)
    cached_deep_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    sparse = index.reverse_many(["SPARSE"], size=100)
    sparse_ms = (perf_counter() - start) * 1000
    assert dense["total"] == count and dense["items"] == index.ids[:100]
    assert dense_page["items"] == index.ids[100:200]
    assert dense_deep["items"] == index.ids[max(0, count - 200):max(0, count - 100)]
    assert cached_deep["items"] == index.ids[max(0, count - 100):]
    assert sparse["total"] == min(1000, count) and sparse["items"] == index.ids[:100]
    print(f"owners={count} dense_first_ms={dense_ms:.2f} dense_cached_page_ms={cached_ms:.3f} "
          f"dense_deep_ms={deep_ms:.2f} dense_cached_deep_ms={cached_deep_ms:.3f} "
          f"sparse_1000_ms={sparse_ms:.2f}")


if __name__ == "__main__":
    main()
