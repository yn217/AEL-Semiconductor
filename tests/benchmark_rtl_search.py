"""Measure local lexical search only, using a temporary synthetic RTL file."""
import argparse
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source
from task_router import ContextSlice, large_rtl_search_hints


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blocks", type=int, default=128)
    args = parser.parse_args()
    if args.blocks < 1:
        parser.error("--blocks must be positive")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        path = root / "large.sv"
        block = b"assign data_out = data_in;\n" * 10000
        with path.open("wb") as stream:
            for _ in range(args.blocks):
                stream.write(block)
            stream.write(b"assign wr_accept = valid & ready;\n")
        source = open_source(path)
        size, step = source.stamp[2], 256 * 1024
        ranges = tuple(ContextSlice("ART-RTL", f"R-{i}", i * step, min(size, (i + 1) * step), "a" * 64)
                       for i in range((size + step - 1) // step))
        for label in ("cold", "warm"):
            start = time.perf_counter()
            hints = large_rtl_search_hints(root, source, ranges, {"wr_accept"})
            print(f"{label}: {1000 * (time.perf_counter() - start):.1f} ms, "
                  f"{size} bytes, {len(hints)} hints")


if __name__ == "__main__":
    main()
