"""Opt-in synthetic navigation benchmark. Builds a temporary RTL source."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import open_source
from sv_adapter import definition_at, _navigation_module, _navigation_units


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--assignments", type=int, default=100001)
    count = parser.parse_args().assignments
    if not 1 <= count <= 500000:
        parser.error("assignments must be between 1 and 500000")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "large.sv"
        path.write_text("module m(input logic clk);\nlogic value;\n"
                        + "assign value = clk;\n" * count + "endmodule\n", encoding="utf8")
        source = open_source(path)
        start = perf_counter()
        result = definition_at(source, count + 2, 16)
        cold = perf_counter() - start
        assert result and result["name"] == "clk"
        start = perf_counter()
        assert definition_at(source, count + 2, 16) == result
        warm = perf_counter() - start
        first, last = _navigation_units(source)[0]
        index = _navigation_module(source, first, last)
        print(f"sourceBytes={last-first} bitmapBytes={len(index[2])+len(index[3])} "
              f"coldSeconds={cold:.3f} warmSeconds={warm:.6f}")


if __name__ == "__main__":
    main()
