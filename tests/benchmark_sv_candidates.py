"""Compare individual and batched conservative SV candidate scans."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source
from sv_adapter import named_design_units, candidate_named_units, candidate_named_units_batch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--packages", type=int, default=2000)
    parser.add_argument("--stride", type=int, default=20)
    args = parser.parse_args()
    if args.packages < 1 or args.stride < 1:
        parser.error("packages and stride must be positive")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "bench.sv"
        with path.open("w", encoding="ascii", newline="\n") as stream:
            for i in range(args.packages):
                stream.write(f"package p{i}; parameter int VALUE_{i:04} = 8; endpackage\n")
                stream.write("//" + "x" * 1020 + "\n")
        source = open_source(path)
        units = sorted(u for group in named_design_units(source).values() for u in group)
        names = [f"VALUE_{i:04}" for i in range(0, args.packages, args.stride)]
        start = perf_counter()
        individual = {n: candidate_named_units(source, units, n) for n in names}
        middle = perf_counter()
        batch = candidate_named_units_batch(source, units, names)
        end = perf_counter()
        if individual != batch:
            raise AssertionError("candidate results differ")
        print(f"bytes={source.stamp[2]} names={len(names)} individual={middle-start:.3f}s "
              f"batch={end-middle:.3f}s equal=True")


if __name__ == "__main__":
    main()
