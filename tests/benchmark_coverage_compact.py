"""Opt-in synthetic comparison of full and bounded coverage summaries."""
import argparse
import json
import platform
import time
import tracemalloc

from benchmark_source_coverage import fixture
import source_coverage_ledger as ledger


def measure(fn):
    tracemalloc.start()
    start = time.perf_counter()
    result = fn()
    elapsed = time.perf_counter() - start
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return result, dict(seconds=round(elapsed, 4), peakAllocatedBytes=peak)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages', type=int, default=2000)
    args = parser.parse_args()
    if not 1 <= args.pages <= 2000:
        parser.error('pages must be between 1 and 2000')
    scope = fixture(args.pages)
    view = ledger.current_view(scope)
    full, a = measure(lambda: ledger.aggregate(scope, view=view))
    compact, b = measure(lambda: ledger.aggregate(scope, view=view, compact=True, region_limit=100))
    full.pop('details')
    full['unresolvedRegions']['regions'] = full['unresolvedRegions']['regions'][:100]
    if full != compact:
        raise AssertionError('compact summary differs from full summary')
    print(json.dumps(dict(pages=args.pages, entries=len(scope['entries']), python=platform.python_version(),
                          platform=platform.system(), full=a, compact=b, parity=True,
                          boundary='aggregation only; input and current_view prebuilt; tracemalloc enabled'), indent=2))


if __name__ == '__main__':
    main()
