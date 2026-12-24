"""Measure VCD signal-name substring lookup on an isolated synthetic index."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import platform
import sqlite3
import statistics
import sys
from tempfile import TemporaryDirectory
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index
import waveform


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--signals", type=int, default=20000)
    parser.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    if not 1 <= args.signals <= waveform.MAX_SIGNALS or args.samples < 1:
        parser.error("invalid signal or sample count")
    with TemporaryDirectory() as folder:
        source, db = Path(folder) / "scale.vcd", Path(folder) / "wave.sqlite"
        with source.open("w", encoding="ascii") as out:
            for i in range(args.signals):
                out.write(f"$var wire 1 c{i} bus_{i:05d}_data $end\n")
            out.write("$enddefinitions $end\n")
        start = time.perf_counter()
        waveform.build(source_index.open_source(source), db)
        build_ms = (time.perf_counter() - start) * 1000
        with closing(sqlite3.connect(db)) as conn:
            mode = conn.execute("SELECT value FROM meta WHERE key='signalSearchIndex'").fetchone()[0]
        term = f"bus_{args.signals - 1:05d}"

        def measure():
            timings = []
            for _ in range(args.samples):
                start = time.perf_counter()
                result = waveform.query(db, search=term)["signals"]
                timings.append((time.perf_counter() - start) * 1000)
            return {"p50Ms": statistics.median(timings),
                    "p95Ms": sorted(timings)[(95 * len(timings) + 99) // 100 - 1]}, result

        indexed, result = measure()
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("UPDATE meta SET value='like' WHERE key='signalSearchIndex'")
        fallback, reference = measure()
        assert result == reference
        print(json.dumps(dict(platform=platform.platform(), python=platform.python_version(),
            sqlite=sqlite3.sqlite_version, signals=args.signals, samples=args.samples,
            mode=mode, buildMs=build_ms, indexed=indexed, fallback=fallback,
            sameResults=True), indent=2))


if __name__ == "__main__":
    main()
