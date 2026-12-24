"""Opt-in benchmark of selected requirement source paint windows. No browser."""
import argparse
import json
import platform
import random
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex
from workbench_scale import summarize


def run(count, samples):
    if not 1 <= count <= 1_000_000 or not 1 <= samples <= 1000:
        raise ValueError("Invalid benchmark size")
    anchors = [dict(id=f"ANC-{i}", kind="Anchor", valid=True, artifact="ART-SPEC",
                    snapshot=dict(span=dict(startLine=i+1, startColumn=2, endLine=i+1, endColumn=4)))
               for i in range(count)]
    req = dict(id="REQ-SCALE", kind="Requirement", title="Scale",
               sourceAnchors=[a["id"] for a in anchors])
    index = BrowseIndex([req, *anchors])

    def window(first):
        return index.impact_ranges("REQ-SCALE", "ART-SPEC", first, min(count, first+191),
                                   source_only=True, binary=True)

    start = perf_counter()
    first = window(1)
    cold = (perf_counter()-start)*1000
    rng, timings = random.Random(42), []
    for _ in range(samples):
        line = rng.randint(1, count)
        start = perf_counter()
        result = window(line)
        timings.append((perf_counter()-start)*1000)
        if len(result) != min(192, count-line+1)*32:
            raise AssertionError("Unexpected paint window size")
    if len(first) != min(count, 192)*32:
        raise AssertionError("Unexpected initial window size")
    return dict(python=platform.python_version(), platform=platform.platform(), anchors=count,
                coldIndexAndWindowMs=cold, warmWindows=summarize(timings),
                maxWireBytes=192*32, scope="Core paint index and binary window only")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchors", type=int, default=100_000)
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(run(args.anchors, args.samples), indent=2))
