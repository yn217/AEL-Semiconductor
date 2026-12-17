"""Opt-in source jump benchmark. Uses a temporary, synthetic UTF-8 file."""
from math import ceil
from pathlib import Path
import platform
from random import Random
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source


def run():
    with TemporaryDirectory() as folder:
        path = Path(folder) / "wide.sv"
        token, count = "信号🙂", 3_200_000
        with path.open("wb") as out:
            out.write(b"// ")
            block = token.encode() * 100_000
            for _ in range(count // 100_000):
                out.write(block)
            out.write(b"\r\nwire tail;\r\n")
        source = open_source(path)
        print(platform.system(), platform.python_version(), "bytes", path.stat().st_size,
              "index payload", len(source.pack_index()))
        reads, spans = [], []
        for index in Random(42).sample(range(count // 2, count), 30):
            column = 4 + index * len(token)
            start = perf_counter()
            tail = source.read(2, 1)
            reads.append((perf_counter() - start) * 1000)
            start = perf_counter()
            span = source.range_text(1, column, 1, column + len(token))
            spans.append((perf_counter() - start) * 1000)
            assert tail == ["wire tail;"] and span == token
        for label, values in (("next line", reads), ("random span", spans)):
            p95 = sorted(values)[ceil(len(values) * .95) - 1]
            print(f"{label}: n={len(values)} p50={median(values):.3f} "
                  f"p95={p95:.3f} max={max(values):.3f} ms")


if __name__ == "__main__":
    run()
