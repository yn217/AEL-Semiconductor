"""Compare sparse seeking and cached line blocks on a synthetic RTL file."""
import json
from pathlib import Path
import platform
import random
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, STRIDE, version
import source_index
from workbench_scale import summarize


class SparseSource(Source):
    def _cached_line_block(self, stream, block, *, build):
        return None

    def _read_line_blocks(self, first, size):
        return None


def run():
    with TemporaryDirectory() as folder:
        path = Path(folder) / 'large.sv'
        with path.open('wb') as stream:
            for i in range(100_000):
                stream.write(f'assign signal_{i} = data & mask;\n'.encode())
        sources = [SparseSource(path, version(path.stat())), Source(path, version(path.stat()))]
        lines = random.Random(42).sample(range(1, 100_001), 1000)
        results = []
        for source in sources:
            times = []
            for line in lines:
                start = perf_counter()
                rows = source.read(line, 1)
                times.append((perf_counter() - start) * 1000)
                if rows != [f'assign signal_{line - 1} = data & mask;']:
                    raise AssertionError('Incorrect source position')
            results.append(summarize(times, correctness_verified=True))
        windows = []
        for source in sources:
            times = []
            for line in lines[:200]:
                start = perf_counter()
                rows = source.read(line, 192)
                times.append((perf_counter() - start) * 1000)
                expected = [f'assign signal_{i} = data & mask;' for i in
                            range(line - 1, min(line + 191, 100_000))]
                if line + 191 >= 100_001:
                    expected.append('')
                if rows != expected:
                    raise AssertionError('Incorrect source window')
            windows.append(summarize(times, correctness_verified=True))
        return dict(platform=platform.platform(), python=platform.python_version(), lines=100_000,
                    samples=len(lines), stride=STRIDE, sparse=results[0], cached=results[1],
                    sparseWindows=windows[0], cachedWindows=windows[1],
                    cacheBytes=source_index._line_block_bytes,
                    scope='Local read including version checks; excludes indexing and browser')


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
