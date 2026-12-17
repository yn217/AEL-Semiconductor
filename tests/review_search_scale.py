"""Opt-in benchmark for snapshot review search; no browser or project writes."""
import argparse
import json
import math
from pathlib import Path
import platform
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=int, default=50_000)
    parser.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    if args.traces < 1 or args.samples < 1:
        parser.error("counts must be positive")
    rows = [dict(id=f"REQ-{i:05}", kind="Requirement", sourceAnchors=[])
            for i in range(min(args.traces, 10_000))]
    rows.extend(dict(id=f"TR-{i:07}", kind="Trace", relation="implemented_by",
                     reviewState="proposed" if i % 2 else "approved",
                     anchors=[], owner="fixture", rationale="candidate",
                     **{"from": {"id": f"REQ-{i % min(args.traces, 10_000):05}"},
                        "to": {"id": "ART-RTL"}}) for i in range(args.traces))
    start = perf_counter()
    index = BrowseIndex(rows)
    build_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    first = index.review_trace_page("REQ-00001")
    cold_ms = (perf_counter() - start) * 1000
    times = []
    for n in range(args.samples):
        start = perf_counter()
        page = index.review_trace_page("REQ-00001", start=n % 2 * 20)
        times.append((perf_counter() - start) * 1000)
        assert page["total"] == first["total"]
    times.sort()
    print(json.dumps(dict(python=platform.python_version(), os=platform.platform(),
                          traces=args.traces, samples=args.samples, indexMs=build_ms,
                          coldSearchMs=cold_ms, warmP50Ms=times[math.ceil(len(times)*.5)-1],
                          warmP95Ms=times[math.ceil(len(times)*.95)-1], warmMaxMs=times[-1],
                          matches=first["total"]), indent=2))


if __name__ == "__main__":
    main()
