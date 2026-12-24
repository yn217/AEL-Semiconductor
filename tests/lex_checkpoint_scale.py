"""Opt-in predecessor lookup benchmark for sparse lexer checkpoints."""
import json
import random
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import LexStateCache, STRIDE


def run(blocks=390625, samples=30):
    cache = LexStateCache(None)
    for block in range(1, blocks):
        cache[block * STRIDE + 1] = block
    rng = random.Random(42)
    queries = [rng.randrange(1, blocks * STRIDE + 1) for _ in range(samples)]
    timings = {'scanMs': [], 'indexedMs': []}
    for name in timings:
        for query in queries:
            start = perf_counter()
            line = max(n for n in cache if n <= query) if name == 'scanMs' else cache.checkpoint(query)[0]
            timings[name].append(round((perf_counter() - start) * 1000, 4))
            if line != (query - 1) // STRIDE * STRIDE + 1:
                raise AssertionError('Incorrect predecessor')
    return dict(blocks=blocks, samples=samples, scope='checkpoint lookup only', **timings)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
