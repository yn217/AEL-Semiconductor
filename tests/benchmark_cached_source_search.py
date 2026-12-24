"""Compare cached search validation with the former stream-based check."""
import argparse
import json
import platform
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source


def run(iterations, rounds):
    if min(iterations, rounds) < 1:
        raise ValueError("iterations and rounds must be positive")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "sample.sv"
        path.write_text("wire needle;\n", encoding="utf8")
        source = open_source(path)
        expected = source.search_page("needle")
        check_path = source.check_cached_path

        def stream_check():
            with path.open("rb") as stream:
                source.check(stream)

        timings = {"stream": [], "path": []}
        for trial in range(rounds):
            for name in (("stream", "path") if trial % 2 == 0 else ("path", "stream")):
                source.check_cached_path = stream_check if name == "stream" else check_path
                start = perf_counter()
                for _ in range(iterations):
                    if source.search_page("needle") != expected:
                        raise AssertionError("Cached result mismatch")
                timings[name].append(round((perf_counter() - start) * 1000, 3))
    return dict(python=platform.python_version(), platform=platform.platform(),
                iterations=iterations, rounds=rounds, rawMs=timings,
                scope="One cached search result; excludes indexing, cold scans and browser")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=3000)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    print(json.dumps(run(args.iterations, args.rounds), indent=2))
