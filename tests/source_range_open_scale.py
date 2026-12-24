"""Compare scoped and separate file opens for source range reads."""
import argparse
import json
from pathlib import Path
import platform
import random
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, version
from performance_summary import summarize_trials


def run(trials=30):
    if not 1 <= trials <= 100:
        raise ValueError("trials must be between 1 and 100")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "large.sv"
        with path.open("wb") as stream:
            for i in range(100_000):
                stream.write(f"assign 信号_{i} = data & mask;\r\n".encode("utf8"))
        source = Source(path, version(path.stat()))
        lines = random.Random(42).sample(range(1, 100_001), 256)

        def separate(first, column, last, end):
            start = source.byte_offset(first, column)
            stop = source.byte_offset(last, end)
            with path.open("rb") as stream:
                source.check(stream)
                stream.seek(start)
                data = stream.read(stop - start)
                source.check(stream)
            return data.decode("utf8").replace("\r\n", "\n")

        timings = [[], []]
        for trial in range(trials):
            for mode in ((0, 1) if trial % 2 == 0 else (1, 0)):
                read = separate if mode == 0 else source.range_text
                started = perf_counter()
                for line in lines:
                    actual = read(line, 8, line, 15)
                    expected = f"assign 信号_{line - 1} = data & mask;"[7:14]
                    if actual != expected:
                        raise AssertionError((line, actual, expected))
                timings[mode].append((perf_counter() - started) * 1000)
        return dict(platform=platform.platform(), python=platform.python_version(),
                    lines=100_000, rangesPerTrial=len(lines), trials=trials,
                    separate=summarize_trials([dict(state="success", elapsedMs=t, correctness=True)
                        for t in timings[0]], required_count=trials),
                    scoped=summarize_trials([dict(state="success", elapsedMs=t, correctness=True)
                        for t in timings[1]], required_count=trials),
                    scope="Separate public coordinate calls vs scoped reads; warm local file and coordinate cache; no HTTP or browser")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    output = json.dumps(run(args.trials), indent=2) + "\n"
    if args.report:
        args.report.write_text(output, encoding="utf8")
    print(output, end="")
