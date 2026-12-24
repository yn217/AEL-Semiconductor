"""Opt-in cold/warm lexical unit index benchmark; no external services."""
import argparse
import json
import math
import platform
import statistics
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source
from sv_adapter import cached_module_units


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mib', type=int, default=16)
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if not 1 <= args.mib <= 1024:
        parser.error('--mib must be 1..1024')
    if not 1 <= args.runs <= 100:
        parser.error('--runs must be 1..100')
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / 'generated.sv'
        body = b'assign result = value & mask; // "quoted" \\ path\n' * 1024
        with path.open('wb') as stream:
            for i in range(max(1, args.mib * 1024**2 // len(body))):
                stream.write(f'module unit_{i};\n'.encode())
                stream.write(body)
                stream.write(b'endmodule\n')
        source = open_source(path)
        cold_times, warm_times = [], []
        for run in range(args.runs):
            cache = root / f'cache-{run}'
            cache.mkdir()
            with patch('source_index.cache_dir', return_value=cache):
                start = perf_counter()
                cold = cached_module_units(root, source)
                middle = perf_counter()
                warm = cached_module_units(root, source)
                end = perf_counter()
            assert cold == warm and cold
            cold_times.append((middle-start)*1000)
            warm_times.append((end-middle)*1000)

        def distribution(values):
            ordered = sorted(values)
            return dict(p50=round(statistics.median(values), 2),
                        p95=round(ordered[math.ceil(.95 * len(values))-1], 2),
                        maximum=round(max(values), 2), samples=[round(v, 2) for v in values])

        report = json.dumps(dict(python=platform.python_version(), os=platform.system(),
            sourceBytes=source.stamp[2], units=sum(map(len, cold.values())),
            runs=args.runs, coldMs=distribution(cold_times), warmMs=distribution(warm_times),
            scope='Synthetic lexical module index; source indexing excluded'), indent=2)
        if args.report:
            args.report.write_text(report + '\n', encoding='utf8')
        print(report)


if __name__ == '__main__':
    main()
