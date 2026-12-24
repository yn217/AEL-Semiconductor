"""Opt-in synthetic specification diff benchmark; source indexing is measured separately."""
import argparse
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index
import spec_diff
from comparison_cache import PagedResults


def run(requirements, compare_memory=False, measure_memory=False):
    if not 1 <= requirements <= 100_000:
        raise ValueError("requirements must be 1..100000")
    with TemporaryDirectory() as folder:
        root = Path(folder)
        paths = [root / "before.md", root / "after.md"]
        for side, path in enumerate(paths):
            with path.open("w", encoding="utf8", newline="\n") as stream:
                for i in range(requirements):
                    body = "変更後" if side and i % 10 == 0 else "変更前"
                    stream.write(f"## REQ-SCALE-{i:07d}\n\n{body} {i}\n\n")
        start = perf_counter()
        before, after = [source_index.open_source(path) for path in paths]
        index_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        pages = PagedResults(spec_diff.compare_disk_sections(before, after), 256 * 1024 * 1024)
        disk_ms = (perf_counter() - start) * 1000
        if len(pages) != (requirements + 9) // 10:
            raise AssertionError("Unexpected change count")
        start = perf_counter()
        first = pages[:100]
        page_ms = (perf_counter() - start) * 1000
        if any(row["kind"] != "edit" for row in first):
            raise AssertionError("Unexpected change classification")
        result = dict(python=platform.python_version(), platform=platform.platform(),
                      requirements=requirements, changes=len(pages), indexMs=index_ms,
                      diskCompareMs=disk_ms, firstPageMs=page_ms,
                      scope="Synthetic local files; Python allocation peak excludes SQLite native memory")
        if measure_memory:
            tracemalloc.start()
            try:
                measured = PagedResults(spec_diff.compare_disk_sections(before, after), 256 * 1024 * 1024)
                _, result["pythonPeakBytes"] = tracemalloc.get_traced_memory()
                if len(measured) != len(pages):
                    raise AssertionError("Repeated comparison differs")
            finally:
                tracemalloc.stop()
        if compare_memory:
            start = perf_counter()
            expected = spec_diff.compare_sections(spec_diff.sections(before), spec_diff.sections(after))
            result["memoryCompareMs"] = (perf_counter() - start) * 1000
            if pages[:] != expected:
                raise AssertionError("Disk and memory comparisons differ")
            result["equivalent"] = True
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requirements", type=int, default=10000)
    parser.add_argument("--compare-memory", action="store_true")
    parser.add_argument("--measure-memory", action="store_true", help="Repeat with Python allocation tracing")
    args = parser.parse_args()
    print(json.dumps(run(args.requirements, args.compare_memory, args.measure_memory), ensure_ascii=False, indent=2))
