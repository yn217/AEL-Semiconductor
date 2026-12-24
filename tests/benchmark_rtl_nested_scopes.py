"""Measure nested RTL scope lookup on synthetic immutable postings."""
import argparse
from collections import OrderedDict
import json
from pathlib import Path
import platform
import statistics
import sys
from threading import Lock
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rtl_candidate_search import RtlCandidateIndex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rows', type=int, default=200000)
    parser.add_argument('--samples', type=int, default=30)
    args = parser.parse_args()
    if args.rows < 1 or args.samples < 1:
        parser.error('positive rows and samples required')
    index = RtlCandidateIndex.__new__(RtlCandidateIndex)
    index._search_lock = Lock()
    index._scope_indexes = OrderedDict()
    index._scope_builds = {}
    index._scope_index_weight = 0
    rows = [((i, i+1, 'write'), {'symbol': f'm.gen{i%1000}.q'}) for i in range(args.rows)]
    index.by_module = {('q', 'write', 'm'): rows}
    scopes = [f'm.gen{i%1000}' for i in range(args.samples)]
    def measure(fn):
        times = []
        for scope in scopes:
            start = perf_counter()
            result = fn(scope)
            times.append((perf_counter()-start)*1000)
            expected = [row for row in rows if row[1]['symbol'].startswith(scope+'.')]
            if result != expected:
                raise AssertionError('scope results differ')
        ordered = sorted(times)
        return {'p50Ms': statistics.median(times), 'p95Ms': ordered[min(len(ordered)-1, (95*len(ordered)-1)//100)],
                'maxMs': max(times)}
    baseline = measure(lambda scope: [row for row in rows if row[1]['symbol'].startswith(scope+'.')])
    start = perf_counter()
    index._nested_entries('q', 'write', scopes[0])
    cold = (perf_counter()-start)*1000
    warm = measure(lambda scope: index._nested_entries('q', 'write', scope))
    print(json.dumps(dict(rows=args.rows, samples=args.samples, platform=platform.platform(),
                          python=platform.python_version(), baseline=baseline, indexBuildMs=cold,
                          warm=warm, scope='synthetic postings only; excludes RTL parsing and HTTP'), indent=2))


if __name__ == '__main__':
    main()
