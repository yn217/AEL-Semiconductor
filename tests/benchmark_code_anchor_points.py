"""Opt-in benchmark of dense code-viewer point lookups on a synthetic snapshot."""
import argparse
import json
from pathlib import Path
import platform
import random
import sys
from time import perf_counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sael.server.code_viewer_view import _end_tree, anchor_point_page


def run(count, samples):
    if not 1 <= count <= 1_000_000 or not 1 <= samples <= 10_000:
        raise ValueError('Invalid benchmark size')
    rows = [dict(id=f'A{i}', startLine=1, endLine=1, version='h',
                 span=dict(startLine=1, startColumn=2*i+1, endLine=1, endColumn=2*i+3))
            for i in range(count)]
    model = SimpleNamespace(_code_view_anchor_index={'rtl': (rows, [1]*count, _end_tree(rows))})
    started = perf_counter()
    anchor_point_page(model, 'rtl', 'h', 1, 1)
    cold = (perf_counter() - started)*1000
    rng, timings = random.Random(42), []
    for _ in range(samples):
        i = rng.randrange(count)
        started = perf_counter()
        result, cursor = anchor_point_page(model, 'rtl', 'h', 1, 2*i+1)
        timings.append((perf_counter() - started)*1000)
        assert [r['id'] for r in result] == [f'A{i}'] and cursor is None
    timings.sort()
    starts, tree, compact = model._code_view_point_indexes['rtl']
    return dict(platform=platform.platform(), python=platform.python_version(), anchors=count,
                samples=samples, coldPointIndexMs=cold, warmP50Ms=timings[(samples-1)//2],
                warmP95Ms=timings[(samples-1)*95//100], warmMaxMs=timings[-1], compact=compact,
                coordinateBytes=(len(starts)*starts.itemsize + len(tree)*tree.itemsize) if compact else None,
                scope='Point index only, excludes snapshot loading and line index')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--anchors', type=int, default=100_000)
    parser.add_argument('--samples', type=int, default=200)
    args = parser.parse_args()
    print(json.dumps(run(args.anchors, args.samples), indent=2))
