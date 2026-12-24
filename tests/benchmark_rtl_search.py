"""Measure local lexical search only, using a temporary synthetic RTL file."""
import argparse
from pathlib import Path
import re
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source
from task_router import ContextSlice, large_rtl_search_hints


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blocks", type=int, default=128)
    parser.add_argument("--prefix-words", type=int, default=0,
                        help="measure many common-prefix search terms")
    args = parser.parse_args()
    if args.blocks < 1:
        parser.error("--blocks must be positive")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        path = root / "large.sv"
        if not 0 <= args.prefix_words <= 10000:
            parser.error("--prefix-words must be between 0 and 10000")
        words = ({f"very_long_common_signal_prefix_{i:04}" for i in range(args.prefix_words)}
                 if args.prefix_words else {"wr_accept"})
        block = (b"very_long_common_signal_prefix_xxxx;\n" if args.prefix_words else
                 b"assign data_out = data_in;\n") * 10000
        with path.open("wb") as stream:
            for _ in range(args.blocks):
                stream.write(block)
            stream.write(("assign " + sorted(words)[0] + " = valid & ready;\n").encode())
        source = open_source(path)
        size, step = source.stamp[2], 256 * 1024
        ranges = tuple(ContextSlice("ART-RTL", f"R-{i}", i * step, min(size, (i + 1) * step), "a" * 64)
                       for i in range((size + step - 1) // step))
        for label in ("cold", "warm"):
            start = time.perf_counter()
            hints = large_rtl_search_hints(root, source, ranges, words)
            print(f"{label}: {1000 * (time.perf_counter() - start):.1f} ms, "
                  f"{size} bytes, {len(hints)} hints")
        if args.prefix_words:
            start = time.perf_counter()
            pattern = re.compile(b"(?:" + b"|".join(re.escape(w.encode()) for w in sorted(words)) + b")")
            with path.open("rb") as stream:
                # The old alternation's compile and scan cost, using the same input.
                while chunk := stream.read(256 * 1024):
                    list(pattern.finditer(chunk))
            print(f"alternation compile + scan: {1000 * (time.perf_counter() - start):.1f} ms")


if __name__ == "__main__":
    main()
