"""Measure bounded review impact lookup on a synthetic trace catalog."""
import argparse
import json
from collections import defaultdict
from pathlib import Path
import platform
import sys
from time import perf_counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gap_workbench import DownstreamIndex, downstream


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requirements', type=int, default=10000)
    args = parser.parse_args()
    if args.requirements < 20:
        parser.error('at least 20 requirements required')
    records, by_kind = {}, defaultdict(list)
    def add(row):
        records[row['id']] = row
        by_kind[row['kind']].append(row)
    for i in range(args.requirements):
        add(dict(id=f'R{i}', kind='Requirement', sourceAnchors=[f'A{i}']))
        add(dict(id=f'O{i}', kind='VerificationObligation', requirementId=f'R{i}'))
        add(dict(id=f'P{i}', kind='VerificationPattern', requirements=[f'R{i}']))
        for j in range(5):
            add(dict(id=f'T{i}-{j}', kind='Trace', relation='implemented_by' if j < 3 else 'verified_by',
                     **{'from': dict(id=f'R{i}' if j < 3 else f'P{i}')}))
    model = SimpleNamespace(records=records, by_kind=by_kind, profile='default')
    gaps = [dict(sourceAnchorRefs=[f'A{i}']) for i in range(20)]
    start = perf_counter()
    baseline = [downstream(model, gap) for gap in gaps]
    scan_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    index = DownstreamIndex(model)
    build_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    indexed = [downstream(model, gap, index) for gap in gaps]
    lookup_ms = (perf_counter() - start) * 1000
    assert indexed == baseline
    print(json.dumps(dict(python=platform.python_version(), os=platform.platform(),
                          requirements=args.requirements, traces=args.requirements * 5, drafts=len(gaps),
                          scanMs=round(scan_ms, 2), indexBuildMs=round(build_ms, 2),
                          indexedLookupMs=round(lookup_ms, 2), equivalent=True), indent=2))


if __name__ == '__main__':
    main()
