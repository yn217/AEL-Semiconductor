"""Opt-in trace paging benchmark. Run with python tests/trace_preview_scale.py."""
import argparse
import json
import math
from pathlib import Path
import platform
import random
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ranges', type=int, default=100_000)
    parser.add_argument('--samples', type=int, default=30)
    args = parser.parse_args()
    if args.ranges < 1 or args.samples < 1:
        parser.error('ranges and samples must be positive')
    refs = [dict(anchorId=f'ANC-{i}', order=i) for i in range(args.ranges)]
    random.Random(42).shuffle(refs)
    trace = dict(id='TR', kind='Trace', relation='implemented_by', reviewState='proposed',
                 **{'from': {'id': 'REQ'}, 'to': {'id': 'RTL'}}, anchors=refs)
    index = BrowseIndex([dict(id='REQ', kind='Requirement', sourceAnchors=['SRC']), trace])
    start = perf_counter()
    first = index.trace_preview_page('TR')
    cold_ms = (perf_counter() - start) * 1000
    assert first['ids'][0] == 'SRC' and first['total'] == args.ranges + 1
    rng = random.Random(43)
    samples = []
    for _ in range(args.samples):
        offset = rng.randrange(args.ranges) // 20 * 20
        start = perf_counter()
        page = index.trace_preview_page('TR', offset)
        samples.append((perf_counter() - start) * 1000)
        assert len(page['ids']) <= 20
        if offset:
            assert page['ids'][0] == f'ANC-{offset - 1}'
    samples.sort()
    compact = dict(trace={k: v for k, v in trace.items() if k != 'anchors'}, preview=first)
    print(json.dumps(dict(python=platform.python_version(), os=platform.platform(), ranges=args.ranges,
        samples=args.samples, coldMs=cold_ms, warmP50Ms=samples[math.ceil(len(samples)*.5)-1],
        warmP95Ms=samples[math.ceil(len(samples)*.95)-1], warmMaxMs=samples[-1],
        fullBytes=len(json.dumps(trace).encode()), pageBytes=len(json.dumps(compact).encode())), indent=2))


if __name__ == '__main__':
    main()
