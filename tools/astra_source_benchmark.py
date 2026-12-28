"""Measure indexed source navigation with an independent sequential oracle.

Reads user files without modifying them. Reports timings and digests only.
"""
import argparse
import json
import math
from pathlib import Path
import platform
import random
import sys
import tempfile
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from sael.source.source_index import LIMIT, Source, version


def distribution(values):
    values = sorted(values)
    def percentile(p):
        return values[max(0, math.ceil(len(values) * p) - 1)]
    return dict(samples=len(values), p50Ms=percentile(.5), p95Ms=percentile(.95),
                p99Ms=percentile(.99), maxMs=values[-1], p99SampleSufficient=len(values) >= 100)


def sequential_oracle(source, wanted):
    found, line, trailing_newline = {}, 0, True
    with source.path.open('rb') as stream:
        source.check(stream)
        while raw := stream.readline(LIMIT + 1):
            if len(raw) > LIMIT:
                raise ValueError('oracle line exceeds source window limit')
            line += 1
            trailing_newline = raw.endswith(b'\n')
            if line in wanted:
                found[line] = raw.removesuffix(b'\n').removesuffix(b'\r').decode('utf8')
        if trailing_newline and line + 1 in wanted:
            found[line + 1] = ''
        source.check(stream)
    if set(found) != wanted:
        raise ValueError('oracle line count differs from index')
    return found


def measure(path, samples=200, seed=42):
    if type(samples) is not int or not 1 <= samples <= 10000:
        raise ValueError('samples must be between 1 and 10000')
    path = Path(path).resolve(strict=True)
    start = perf_counter()
    source = Source(path, version(path.stat()))
    index_ms = (perf_counter() - start) * 1000
    lines = random.Random(seed).sample(range(1, source.lines + 1), min(samples, source.lines))
    expected = sequential_oracle(source, set(lines))
    passes = {}
    for label in ('firstPass', 'repeatPass'):
        times = []
        for line in lines:
            start = perf_counter()
            actual = source.read(line, 1)
            times.append((perf_counter() - start) * 1000)
            if actual != [expected[line]]:
                raise AssertionError('indexed source differs from sequential oracle')
        passes[label] = distribution(times)
    return dict(sourceDigest=source.hash, bytes=source.stamp[2], lines=source.lines, seed=seed,
                indexMs=index_ms, platform=platform.platform(), python=platform.python_version(),
                correctnessVerified=True, **passes,
                scope='Local single-line reads. OS cache is uncontrolled. Excludes browser and oracle time.')


def synthetic(path, count):
    if not 1 <= count <= 100_000_000:
        raise ValueError('synthetic line count out of range')
    with path.open('wb') as stream:
        for first in range(0, count, 8192):
            stream.write(b''.join(f'assign signal_{i} = data & mask;\n'.encode('ascii')
                                  for i in range(first, min(first + 8192, count))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--file', type=Path)
    group.add_argument('--synthetic-lines', type=int)
    parser.add_argument('--samples', type=int, default=200)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    if args.file:
        result = measure(args.file, args.samples, args.seed)
    else:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'synthetic.sv'
            synthetic(path, args.synthetic_lines)
            result = measure(path, args.samples, args.seed)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
