"""Measure module-scoped posting selection on synthetic syntax nodes."""
import argparse
from pathlib import Path
from statistics import median
import sys
from time import perf_counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rtl_candidate_search import RtlCandidateIndex


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--modules', type=int, default=1000)
    parser.add_argument('--per-module', type=int, default=100)
    parser.add_argument('--samples', type=int, default=30)
    args = parser.parse_args()
    if min(args.modules, args.per_module, args.samples) < 1:
        parser.error('counts must be positive')
    nodes = []
    for module in range(args.modules):
        for _ in range(args.per_module):
            offset = len(nodes) * 10
            nodes.append(dict(startByte=offset, endByte=offset + 5,
                span={}, locator=dict(nodeKind='ContinuousAssign', symbol=f'm{module}.ready')))
    parsed = SimpleNamespace(nodes=nodes, parseLevel='synthetic', diagnostics=[],
                             assignment_reads=[], assignment_controls=[])
    index = RtlCandidateIndex(parsed, 'RTL', 'S', 'P')
    scope = f'm{args.modules // 2}'
    def scan():
        entries = [item for _, item in index.by_symbol['ready', 'write']
                   if item['symbol'].startswith(scope + '.')]
        return len(entries), [item['byteStart'] for item in entries[:20]]
    def scoped():
        entries, total = index._select(('ready',), 'write', scope, 20)
        return total, [item['byteStart'] for item in entries]
    times = [[], []]
    for trial in range(args.samples):
        results = {}
        for i in ((0, 1) if trial % 2 == 0 else (1, 0)):
            start = perf_counter()
            results[i] = (scan, scoped)[i]()
            times[i].append((perf_counter() - start) * 1000)
        assert results[0] == results[1]
    for name, values in zip(('global scan', 'module postings'), times):
        ordered = sorted(values)
        print(f'{name}: p50={median(values):.3f}ms p95={ordered[(95*len(values)+99)//100-1]:.3f}ms')


if __name__ == '__main__':
    main()
