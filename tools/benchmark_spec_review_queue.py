"""Measure local specification-review queue paging on synthetic requirements."""
import argparse
import json
import math
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sael.review import spec_review_store


def fixture(root, count):
    records = {"ART": {"path": "spec.md"}}
    spans, requirements = {}, []
    for i in range(count):
        anchor, rid = f"A{i:08}", f"REQ-{i:08}"
        records[anchor] = {"artifact": "ART"}
        spans[anchor] = dict(startLine=i+1, startColumn=1, endLine=i+1, endColumn=2)
        record = dict(kind="Requirement", id=rid, title=rid, statement="Synthetic requirement",
                      applicability={"profiles": ["default"]}, sourceAnchors=[anchor])
        records[rid] = record
        requirements.append(record)
    return SimpleNamespace(root=Path(root), records=records, anchor_spans=spans, resolved=set(spans),
                           sources={}, by_kind={"Requirement": requirements}, snapshot_id="synthetic-v1",
                           profile="default")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requirements", type=int, default=10000)
    parser.add_argument("--samples", type=int, default=12)
    args = parser.parse_args()
    if not 1 <= args.requirements <= 100000 or not 1 <= args.samples <= 100:
        parser.error("requirements must be 1–100000 and samples 1–100")
    with tempfile.TemporaryDirectory() as directory:
        model = fixture(directory, args.requirements)
        start = perf_counter()
        page = spec_review_store.page(model, "source_quality")
        cold = (perf_counter() - start) * 1000
        timings = []
        for _ in range(args.samples):
            start = perf_counter()
            spec_review_store.page(model, "source_quality", queue_id=page["queueId"])
            timings.append((perf_counter() - start) * 1000)
    ordered = sorted(timings)
    print(json.dumps(dict(fixture="synthetic requirements; local SQLite; API logic only",
                          requirements=args.requirements, samples=args.samples, coldMs=round(cold, 2),
                          warmP50Ms=round(ordered[(len(ordered)-1)//2], 2),
                          warmP95Ms=round(ordered[math.ceil(len(ordered)*0.95)-1], 2)), indent=2))


if __name__ == "__main__":
    main()
