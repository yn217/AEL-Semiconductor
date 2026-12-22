"""Compare wide ASCII source indexing against a Git revision on a synthetic file."""
import argparse
import importlib.util
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import source_index


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", default="71db5fe")
    parser.add_argument("--mib", type=int, default=32)
    parser.add_argument("--samples", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.mib <= 1024 or not 1 <= args.samples <= 30:
        parser.error("mib must be 1..1024 and samples 1..30")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        baseline = root / "baseline_index.py"
        baseline.write_bytes(subprocess.check_output(
            ["git", "show", f"{args.baseline}:source_index.py"], cwd=ROOT))
        spec = importlib.util.spec_from_file_location("baseline_index", baseline)
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        path = root / "wide.sv"
        with path.open("wb") as stream:
            for _ in range(args.mib):
                stream.write(b"a" * (1024 * 1024))
            stream.write("🙂甲\r\ntail\n".encode())
        timings = {"baseline": [], "current": []}
        for i in range(args.samples):
            results = []
            versions = [("baseline", old), ("current", source_index)]
            for label, module in versions[::1 if i % 2 == 0 else -1]:
                start = time.perf_counter()
                source = module.Source(path, module.version(path.stat()))
                timings[label].append((time.perf_counter() - start) * 1000)
                results.append((source.hash, source.lf_hash, source.lines, source.pack_index()))
            if results[0] != results[1]:
                raise AssertionError("Index differs from baseline")
        print({label: {"median_ms": round(statistics.median(values), 2), "samples_ms": values}
               for label, values in timings.items()})


if __name__ == "__main__":
    main()
