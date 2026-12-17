"""Measure paint-range preparation for dense links without launching a browser."""
import argparse
import json
from pathlib import Path
import platform
from random import Random
from threading import Lock
from time import perf_counter
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchors", type=int, default=100_000)
    args = parser.parse_args()
    if args.anchors < 1:
        parser.error("anchors must be positive")
    rng = Random(42)
    targets = []
    for i in range(args.anchors):
        line = rng.randrange(1, args.anchors + 1)
        targets.append({"anchor": {"id": f"ANC-{i}", "valid": True,
            "artifact": f"RTL-{i % 4}", "snapshot": {"span": {
                "startLine": line, "startColumn": 1,
                "endLine": line, "endColumn": 10}}}})
    index = BrowseIndex([])
    impact = {"targets": targets, "_rangeLock": Lock()}
    start = perf_counter()
    index.prepare_ranges(impact)
    summary = (perf_counter() - start) * 1000
    assert impact["activeCount"] == args.anchors
    assert not impact["rangeIndexes"]
    start = perf_counter()
    index.prepare_ranges(impact, "RTL-0")
    paint = (perf_counter() - start) * 1000
    assert len(impact["rangeIndexes"]) == 1
    start = perf_counter()
    for _ in range(30):
        index.prepare_ranges(impact, "RTL-0")
    warm = (perf_counter() - start) * 1000 / 30
    print(json.dumps({"python": platform.python_version(), "os": platform.platform(),
        "anchors": args.anchors, "summaryMs": round(summary, 3), "firstArtifactMs": round(paint, 3),
        "cachedMeanMs": round(warm, 6), "samplesCached": 30}, indent=2))


if __name__ == "__main__":
    main()
