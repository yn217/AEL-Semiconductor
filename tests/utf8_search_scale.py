"""Opt-in synthetic UTF-8 source search benchmark, excluding index creation."""
import argparse
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    samples = {'textScan': [], 'utf8Window': []}
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'mixed.sv'
        with path.open('wb') as out:
            for _ in range(100):
                out.write('// 日本語の仕様と信号\n'.encode('utf8') * 10000)
            out.write(b'assign target_signal = 1;\n')
        source = Source(path, version(path.stat()))
        fast = source._search_absent_page
        for iteration in range(3):
            order = list(samples) if iteration % 2 == 0 else list(reversed(samples))
            for mode in order:
                source._search_pages.clear()
                source._column_offsets.clear()
                source._search_absent_page = fast if mode == 'utf8Window' else lambda *args: None
                start = perf_counter()
                cursor, hits = dict(line=1, column=1), []
                while cursor:
                    page = source.search_page('target_signal', **cursor)
                    hits.extend((item['line'], item['column']) for item in page['items'])
                    cursor = page['next']
                samples[mode].append((perf_counter() - start) * 1000)
                if hits != [(1_000_001, 8)]:
                    raise AssertionError(hits)
    report = dict(scope='synthetic UTF-8 literal search; indexing excluded', lines=1_000_001,
                  platform=platform.platform(), python=platform.python_version(), rawMs=samples)
    output = json.dumps(report, indent=2)
    print(output)
    if args.report:
        args.report.write_text(output + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
