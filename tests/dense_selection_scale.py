"""Opt-in benchmark for a dense source selection inside a large artifact."""
import argparse
import json
from pathlib import Path
import platform
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--anchors', type=int, default=100000)
    parser.add_argument('--dense', type=int, default=2000)
    parser.add_argument('--samples', type=int, default=30)
    args = parser.parse_args()
    if not 1 <= args.dense <= args.anchors or args.samples < 1:
        parser.error('invalid anchor counts or sample count')
    rows = [dict(id=f'A-{i}', kind='Anchor', artifact='RTL', valid=True,
                 snapshot=dict(span=dict(startLine=1 if i < args.dense else i+1, startColumn=2,
                                         endLine=1 if i < args.dense else i+1, endColumn=7)))
            for i in range(args.anchors)]
    index = BrowseIndex(rows, force_lazy_anchors=True)
    times = []
    for _ in range(args.samples):
        start = time.perf_counter()
        state = index.warm_selection('RTL', (1, 3, 1, 6))
        page = index.selection_page('RTL', 1, 3, 1, 6, size=20)
        times.append((time.perf_counter() - start) * 1000)
        assert state == 'ready' and page['total'] == args.dense
    first_ms = times[0]
    times.sort()
    print(json.dumps(dict(platform=platform.platform(), python=platform.python_version(),
        anchors=args.anchors, dense=args.dense, samples=args.samples,
        extraIndexBuilt='RTL' in index.selection_indexes,
        firstMs=round(first_ms, 3),
        p50Ms=round(times[(len(times)-1)//2], 3),
        p95Ms=round(times[(95*len(times)+99)//100-1], 3), maxMs=round(times[-1], 3)), indent=2))


if __name__ == '__main__':
    main()
