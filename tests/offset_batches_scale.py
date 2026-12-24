"""Opt-in comparison of sparse-index metadata reads on a temporary SQLite file."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import platform
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import _offset_batches
from workbench_scale import summarize


def run(count=4096, samples=30):
    if not 1 <= count <= 100000 or not 1 <= samples <= 1000:
        raise ValueError("Invalid benchmark size")
    with TemporaryDirectory() as folder:
        with closing(sqlite3.connect(Path(folder) / "offsets.sqlite")) as db:
            db.execute("CREATE TABLE offsets(path PRIMARY KEY,stamp,digest,lines,data,checksum)")
            db.executemany("INSERT INTO offsets VALUES(?,?,?,?,?,?)",
                           [(str(i), "s", "h", 256, bytes(8 * (1 + i % 128)), "c")
                            for i in range(count)])
            db.commit()
            items = [(i, str(i)) for i in range(count)]

            def baseline():
                return [db.execute("SELECT stamp,digest,lines,data,checksum FROM offsets WHERE path=?",
                                   (path,)).fetchone() for _, path in items]

            def candidate():
                return [row for _, _, row in _offset_batches(db, items)]

            expected = baseline()
            assert candidate() == expected
            timings = {"baseline": [], "batched": []}
            for trial in range(samples):
                order = [("baseline", baseline), ("batched", candidate)]
                if trial % 2:
                    order.reverse()
                for name, operation in order:
                    start = perf_counter()
                    result = operation()
                    timings[name].append((perf_counter() - start) * 1000)
                    assert result == expected
            return dict(platform=platform.platform(), python=platform.python_version(),
                        sqlite=sqlite3.sqlite_version, files=count, samples=samples,
                        cache="warm SQLite and OS cache; alternating order",
                        scope="Index row retrieval only; excludes stat, hashing and browser",
                        timings={key: summarize(values) for key, values in timings.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, default=4096)
    parser.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    print(json.dumps(run(args.files, args.samples), indent=2))
