"""Measure warm exact and overlapping source previews without HTTP or rendering."""
import hashlib
import json
import platform
import statistics
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, version


class PreviousValidation(Source):
    def check_cached_path(self):
        with self.path.open('rb') as stream:
            self.check(stream)


def main():
    with TemporaryDirectory() as folder:
        path = Path(folder) / 'large.sv'
        with path.open('wb') as stream:
            for i in range(100000):
                stream.write(f'assign signal_{i} = data & mask;\r\n'.encode())
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        sources = [PreviousValidation(path, version(path.stat())), Source(path, version(path.stat()))]
        for source in sources:
            source.preview(1, 192)
            source.preview(193, 192)
        results = {}
        for name, first in [('exact', 1), ('overlap', 100)]:
            timings = [[], []]
            for trial in range(30):
                for mode in ((0, 1) if trial % 2 == 0 else (1, 0)):
                    started = perf_counter()
                    for _ in range(100):
                        page = sources[mode].preview(first, 192)
                        assert page['rows'][0].startswith(f'assign signal_{first - 1} =')
                    timings[mode].append((perf_counter() - started) * 1000)
            results[name] = {}
            for label, values in zip(('previous', 'pathStat'), timings):
                values.sort()
                results[name][label] = dict(p50=statistics.median(values), p95=values[28], maximum=values[-1])
    print(json.dumps(dict(platform=platform.platform(), python=platform.python_version(),
                          fixtureSha256=digest, lines=100000, requestsPerTrial=100, trials=30,
                          milliseconds=results), indent=2))


if __name__ == '__main__':
    main()
