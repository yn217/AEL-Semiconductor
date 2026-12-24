"""Measure candidate union only, using synthetic postings (no parser or HTTP)."""
from heapq import merge
from itertools import groupby
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rtl_candidate_search import RtlCandidateIndex


def main():
    count = 30000
    nodes = [dict(startByte=i*20, endByte=i*20+15,
                  span=dict(startLine=i+1, startColumn=1, endLine=i+1, endColumn=16),
                  locator=dict(symbol=f'm.q{i}', nodeKind='ContinuousAssign')) for i in range(count)]
    parsed = SimpleNamespace(nodes=nodes, parseLevel='L1', diagnostics=[], assignment_controls=[],
        assignment_reads=[(s, i*20, i*20+15) for i in range(count) for s in ('a', 'b' if i % 2 else 'c')])
    index = RtlCandidateIndex(parsed, 'RTL', 'S', 'P')
    symbols = ('a', 'b', 'c')

    def merged_count():
        streams = [iter(index.by_symbol.get((s, 'read'), ())) for s in symbols]
        return sum(1 for _ in groupby(merge(*streams, key=lambda e: e[0]), key=lambda e: e[0]))

    start = perf_counter()
    selected, total = index._select(symbols, 'read', 'm', 20)
    cold = (perf_counter()-start)*1000
    start = perf_counter()
    for _ in range(20):
        assert merged_count() == total
    baseline = (perf_counter()-start)*1000/20
    start = perf_counter()
    for _ in range(20):
        assert index._select(symbols, 'read', 'm', 20) == (selected, total)
    warm = (perf_counter()-start)*1000/20
    print(f'rows={count} total={total} cold_ms={cold:.1f} merge_ms={baseline:.1f} bitmap_ms={warm:.1f}')


if __name__ == '__main__':
    main()
