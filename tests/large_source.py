"""Run once with python tests/large_source.py. No persistent fixtures."""
import sys
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Changed, PAGE, open_source

LINES = 1_000_000


def rtl(n):
    if n == 1:
        return "module large_source(input logic clk);"
    if n == LINES:
        return "endmodule"
    return f"  wire signal_{n:07d} = clk; // generated"


def run(path):
    with path.open("w", encoding="utf8", newline="\r\n") as stream:
        for n in range(1, LINES):
            stream.write(rtl(n) + "\n")
        stream.write(rtl(LINES))
    size = path.stat().st_size
    start = perf_counter()
    source = open_source(path)
    build = perf_counter() - start
    assert source.lines == LINES
    print(f"{size:,} bytes, index {build:.3f} s, "
          f"offset payload {len(source.offsets) * source.offsets.itemsize:,} bytes")

    starts = Random(42).sample(range(LINES - 50_000, LINES - PAGE), 31)
    starts.append(LINES - PAGE + 1)
    timings = []
    for first in starts:
        start = perf_counter()
        rows = source.read(first, PAGE)
        timings.append((perf_counter() - start) * 1000)
        assert rows == [rtl(i) for i in range(first, first + PAGE)]
    print(f"{len(starts)} warm reads of {PAGE} lines near EOF, "
          f"mean {sum(timings)/len(timings):.3f} ms, max {max(timings):.3f} ms")

    with path.open("ab") as stream:
        stream.write(b"\r\n")
    try:
        source.read(LINES, 1)
    except Changed:
        print("Changed detected")
    else:
        raise AssertionError("stale index accepted")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp) / "large.sv")
