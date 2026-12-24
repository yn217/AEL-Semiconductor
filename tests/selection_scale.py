"""Opt-in synthetic RTL selection index benchmark. No browser or EDA tools required."""
import argparse
import json
from pathlib import Path
import platform
import random
import sys
import time
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--anchors", type=int, default=100_000)
    parser.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    if args.anchors < 1 or args.samples < 1:
        parser.error("anchors and samples must be positive")
    rng = random.Random(42)
    rows = []
    for i in range(args.anchors):
        line, col = rng.randrange(1, 1_000_001), rng.randrange(1, 500)
        rows.append(dict(id=f"ANC-{i}", kind="Anchor", artifact="RTL", valid=True,
                         snapshot=dict(span=dict(startLine=line, startColumn=col,
                                                 endLine=line + 1, endColumn=col))))
    start = time.perf_counter()
    index = BrowseIndex(rows)
    browse_build_ms = (time.perf_counter() - start) * 1000
    tracemalloc.start()
    start = time.perf_counter()
    index.selection_page("RTL", 1, 1, 2, 1)
    build_ms = (time.perf_counter() - start) * 1000
    retained, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    samples = []
    for _ in range(args.samples):
        line = rng.randrange(1, 1_000_001)
        start = time.perf_counter()
        index.selection_page("RTL", line, 1, line, 500)
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    print(json.dumps(dict(platform=platform.platform(), python=platform.python_version(),
        anchors=args.anchors, samples=args.samples, browseBuildMs=round(browse_build_ms, 2),
        firstSelectionMsWithTracing=round(build_ms, 2),
        selectionIndexBuilt="RTL" in index.selection_indexes,
        selectionRetainedBytes=retained, selectionPeakBytes=peak, p50Ms=round(samples[(len(samples)-1)//2], 4),
        p95Ms=round(samples[min(len(samples)-1, (95*len(samples)+99)//100-1)], 4),
        maxMs=round(samples[-1], 4)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
