"""Opt-in synthetic global-search benchmark; no project files are modified."""
import argparse
import json
import math
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import global_source_page, open_source


def summary(values):
    ordered = sorted(values)
    return dict(p50Ms=ordered[math.ceil(len(ordered) * .50) - 1],
                p95Ms=ordered[math.ceil(len(ordered) * .95) - 1], maxMs=ordered[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--files', type=int, default=32)
    parser.add_argument('--kib', type=int, default=1024)
    parser.add_argument('--samples', type=int, default=10)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if min(args.files, args.kib, args.samples) < 1:
        parser.error('counts must be positive')
    with TemporaryDirectory() as directory:
        root = Path(directory)
        catalog, sources = [], {}
        line = b'assign data_out = data_in; // synthetic RTL\n'
        block = (line * (1024 // len(line) + 1))[:1024]
        started = perf_counter()
        for i in range(args.files):
            path = root / f'{i}.sv'
            path.write_bytes(block * args.kib + b'\n')
            key = f'RTL-{i}'
            catalog.append(dict(id=key))
            sources[key] = open_source(path)
        indexing = (perf_counter() - started) * 1000
        results = {}
        for mode in ('unique-term', 'repeated-term'):
            samples = []
            for i in range(args.samples):
                term = f'absent_{i}' if mode == 'unique-term' else 'repeated_absent'
                cursor = dict(index=0, line=1, column=1)
                start = perf_counter()
                while cursor is not None:
                    page = global_source_page(catalog, sources, term, **cursor)
                    if page['items']:
                        raise AssertionError('Unexpected match')
                    next_cursor = page['next']
                    cursor = (dict(index=next_cursor['index'], **next_cursor['position'])
                              if next_cursor else None)
                samples.append((perf_counter() - start) * 1000)
            results[mode] = dict(summary=summary(samples), rawMs=samples)
        report = dict(os=platform.platform(), python=platform.python_version(),
                      files=args.files, kibPerFile=args.kib, samples=args.samples,
                      indexingAndGenerationMs=indexing,
                      cacheNote='OS cache may be warm; repeated-term reuses source search caches.',
                      results=results)
    output = json.dumps(report, indent=2) + '\n'
    if args.report:
        args.report.write_text(output, encoding='utf8')
    print(output, end='')


if __name__ == '__main__':
    main()
