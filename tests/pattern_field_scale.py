"""Measure deferred pattern summaries and bounded field pages on synthetic links."""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import browse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--links", type=int, default=30_000)
    args = parser.parse_args()
    if args.links <= browse.PATTERN_LINK_DEFER:
        parser.error("links must exceed the deferred threshold")
    rows = [
        dict(id="VP-A", kind="VerificationPattern", title="Pattern",
             profiles=["default"], lifecycle="active", requirements=[]),
        dict(id="SVA-A", kind="Artifact", artifactKind="sva", path="a.sv"),
        dict(id="A-1", kind="Anchor", valid=True, artifact="SVA-A",
             snapshot=dict(span=dict(startLine=1, startColumn=1, endLine=1, endColumn=2))),
    ]
    for i in range(args.links):
        rows.append(dict(id=f"T-{i}", kind="Trace", relation="observed_by",
            reviewState="approved" if i % 2 else "proposed",
            **{"from": {"id": "VP-A", "fieldId": "CP-1"}}, to={"id": "SVA-A"},
            anchors=[dict(anchorId="A-1")]))
    index = browse.BrowseIndex(rows)
    tracemalloc.start()
    start = perf_counter()
    summary = index.deferred_pattern("VP-A")
    summary_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    for offset in (0, 20, 40):
        page = index.pattern_field_page("VP-A", "observed", "CP-1", offset)
        assert page["total"] == args.links and len(page["items"]) == 20
    page_ms = (perf_counter() - start) * 1000
    retained, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert summary[0]["total"] == args.links and not index.pattern_field_indexes
    print(json.dumps(dict(links=args.links, summaryMs=round(summary_ms, 2),
        threePagesMs=round(page_ms, 2), retainedBytes=retained, peakBytes=peak,
        memoryTracingEnabled=True), indent=2))


if __name__ == "__main__":
    main()
