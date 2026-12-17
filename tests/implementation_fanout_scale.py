"""Opt-in synthetic single-Trace comparison-window benchmark; no browser required."""
import argparse
import json
import math
from pathlib import Path
import platform
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ranges', type=int, default=10_000)
    parser.add_argument('--samples', type=int, default=30)
    args = parser.parse_args()
    if args.ranges < 1 or args.samples < 1:
        parser.error('ranges and samples must be positive')
    rows = [dict(id='REQ', kind='Requirement', title='Root', sourceAnchors=[]),
            dict(id='ART', kind='Artifact', artifactKind='rtl', path='rtl.sv')]
    rows.extend(dict(id=f'ANC-{i}', kind='Anchor', valid=True, artifact='ART',
                     snapshot=dict(span=dict(startLine=i+1, endLine=i+1, startColumn=1, endColumn=2)))
                for i in range(args.ranges))
    rows.append(dict(id='TR', kind='Trace', relation='implemented_by', reviewState='approved',
                     **{'from': {'id': 'REQ'}, 'to': {'id': 'ART'}},
                     anchors=[dict(anchorId=f'ANC-{i}', order=i) for i in range(args.ranges)]))
    start = perf_counter()
    index = BrowseIndex(rows)
    index_ms = (perf_counter()-start)*1000
    start = perf_counter()
    window = index.window('REQ')
    cold_ms = (perf_counter()-start)*1000
    samples = []
    for _ in range(args.samples):
        start = perf_counter()
        page = index.window('REQ')
        samples.append((perf_counter()-start)*1000)
        assert page['loaded'] == ['REQ']
    samples.sort()
    assert window['impact']['value']['activeCount'] == args.ranges if 'impact' in window else True
    print(json.dumps(dict(python=platform.python_version(), os=platform.platform(), ranges=args.ranges,
        indexMs=index_ms, coldWindowMs=cold_ms, warmP50Ms=samples[math.ceil(len(samples)*.5)-1],
        warmP95Ms=samples[math.ceil(len(samples)*.95)-1], warmMaxMs=samples[-1],
        fullRowsBytes=len(json.dumps(rows).encode()), windowBytes=len(json.dumps(window).encode())), indent=2))


if __name__ == '__main__':
    main()
