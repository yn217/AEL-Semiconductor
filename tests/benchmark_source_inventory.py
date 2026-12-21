"""Compare eager and paged inventory builds on a deterministic synthetic spec."""
import argparse
import json
from pathlib import Path
import sys
import time
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_inventory


class SyntheticLines:
    def __init__(self, sections):
        self.sections = sections

    def __len__(self):
        return self.sections * 3

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        if not 0 <= index < len(self):
            raise IndexError(index)
        section, part = divmod(index, 3)
        return (f"# Requirement {section}", f"Signal {section} shall hold its value.", "")[part]


def measure(builder, lines):
    tracemalloc.start()
    start = time.perf_counter()
    result = builder("ART-BENCH", lines, [])
    elapsed = time.perf_counter() - start
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    summary = dict(seconds=round(elapsed, 3), peakPythonBytes=peak,
                   units=result["unitCount"], digest=result["inventoryDigest"])
    if "pages" in result:
        start = time.perf_counter()
        rows, total = result["pages"].page(max(0, result["unitCount"] - 100), 100)
        summary.update(lastPageSeconds=round(time.perf_counter() - start, 4),
                       lastPageCount=len(rows), total=total)
        result["pages"].close()
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sections", type=int, default=10000)
    args = parser.parse_args()
    if args.sections < 1:
        parser.error("--sections must be positive")
    lines = SyntheticLines(args.sections)
    eager = measure(source_inventory.build, lines)
    paged = measure(source_inventory.build_paged, lines)
    if (eager["units"], eager["digest"]) != (paged["units"], paged["digest"]):
        raise SystemExit("Inventory results differ")
    print(json.dumps(dict(eager=eager, paged=paged), indent=2))
