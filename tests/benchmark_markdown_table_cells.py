"""Compare plain table splitting against the full Markdown cell parser."""
import argparse
import json
import platform
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import markdown_table_cells, _markdown_table_cells_complex


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=100000)
    args = parser.parse_args()
    if args.rows < 1:
        parser.error("--rows must be positive")
    rows = [f"| REQ-{i:06d} | 読み出し条件 | :---: |" for i in range(args.rows)]
    results = {}
    outputs = []
    for name, split in (("complex", _markdown_table_cells_complex), ("fast", markdown_table_cells)):
        start = perf_counter()
        outputs.append([split(row) for row in rows])
        results[name + "Ms"] = round((perf_counter() - start) * 1000, 2)
    if outputs[0] != outputs[1]:
        raise AssertionError("Cell results differ")
    print(json.dumps(dict(rows=args.rows, equal=True, python=platform.python_version(),
                          system=platform.platform(), scope="Cell splitting only", **results), indent=2))


if __name__ == "__main__":
    main()
