"""Opt-in microbenchmark for cached source-column predecessor lookup."""
import argparse
import json
from pathlib import Path
import platform
import random
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import ColumnOffsets


def run(queries=20000, rounds=5, seed=42):
    if min(queries, rounds) < 1:
        raise ValueError("queries and rounds must be positive")
    cache = ColumnOffsets()
    for i in range(128):
        cache[i // 4 + 1, i % 4 * 10 + 1] = i
    rng = random.Random(seed)
    positions = [(rng.randrange(1, 65), rng.randrange(1, 50)) for _ in range(queries)]

    def scan(line, column):
        prior = None
        for (ln, col), pos in cache.items():
            if ln == line and col <= column and (prior is None or col > prior[0]):
                prior = col, pos
        return prior

    for position in positions:
        if scan(*position) != cache.predecessor(*position):
            raise AssertionError("Predecessor mismatch")
    timings = {"scan": [], "indexed": []}
    methods = {"scan": scan, "indexed": cache.predecessor}
    for trial in range(rounds):
        for name in (("scan", "indexed") if trial % 2 == 0 else ("indexed", "scan")):
            start = perf_counter()
            for position in positions:
                methods[name](*position)
            timings[name].append((perf_counter() - start) * 1000)
    return dict(python=platform.python_version(), os=platform.platform(), seed=seed,
                entries=len(cache), queries=queries, rounds=rounds, rawMs=timings,
                scope="In-memory predecessor lookup only; excludes file I/O and rendering")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", type=int, default=20000)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = json.dumps(run(args.queries, args.rounds, args.seed), indent=2) + "\n"
    if args.report:
        args.report.write_text(result, encoding="utf8")
    print(result, end="")
