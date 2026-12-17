"""Opt-in matrix indexing profile: python tests/matrix_scale.py [requirements] [traces per requirement]."""
import json
import sys
from time import perf_counter

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex
from matrix_index import MatrixIndex


def fixture(requirement_count, traces_per_requirement):
    profile = "p"
    rows = [
        {"id": "ART", "kind": "Artifact", "artifactKind": "rtl", "path": "rtl/top.sv",
         "profiles": [profile], "title": "Top", "hash": "0" * 64, "lines": 100},
        {"id": "A", "kind": "Anchor", "valid": True, "artifact": "ART",
         "snapshot": {"span": {"startLine": 1, "endLine": 1, "startColumn": 1, "endColumn": 2}}},
    ]
    for i in range(requirement_count):
        rid = f"REQ-{i:07}"
        rows.append({"id": rid, "kind": "Requirement", "lifecycle": "active",
                     "verificationScope": "leaf", "applicability": {"profiles": [profile]},
                     "sourceAnchors": ["A"],
                     "acceptance": [{"id": "AC-0", "expected": "write"},
                                    {"id": "AC-1", "expected": "read"}],
                     "requiredRelations": ["implemented_by"], "title": "Synthetic requirement",
                     "statement": "FIFO behavior"})
        for j in range(2):
            rows.append({"id": f"OB-{i:07}-{j}", "kind": "VerificationObligation",
                         "profileId": profile, "requirementId": rid, "acceptanceId": f"AC-{j}",
                         "applicability": "applicable", "condition": "always", "viewpoint": "safety"})
        for j in range(traces_per_requirement):
            rows.append({"id": f"TR-{i:07}-{j}", "kind": "Trace", "reviewState": "proposed",
                         "scope": [profile], "from": {"id": rid}, "to": {"id": "ART"},
                         "relation": "implemented_by", "anchors": [{"anchorId": "A"}]})
    return profile, rows


def main():
    requirements = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    traces = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    profile, records = fixture(requirements, traces)
    start = perf_counter()
    browse = BrowseIndex(records)
    browse_build_ms = (perf_counter() - start) * 1000
    catalog = browse.catalog
    start = perf_counter()
    reverse = browse.reverse_many(["A"], size=100)
    reverse_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    cached_reverse = browse.reverse_many(["A"], start=100, size=100)
    cached_reverse_ms = (perf_counter() - start) * 1000
    assert reverse["total"] == requirements and len(reverse["items"]) == 100
    assert cached_reverse["items"] != reverse["items"]
    start = perf_counter()
    index = MatrixIndex(records, profile)
    build_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    first = index.page(size=100)
    first_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    cached = index.page(term="fifo", size=100)
    filter_ms = (perf_counter() - start) * 1000
    wire_bytes = len(json.dumps(first, separators=(",", ":")).encode())
    full_snapshot_bytes = len(json.dumps(records, separators=(",", ":")).encode())
    catalog_bytes = len(json.dumps(catalog, separators=(",", ":")).encode())
    assert len(first["items"]) == 100 and first["total"] == requirements * 2
    assert len(cached["items"]) == 100 and cached["total"] == requirements * 2
    assert "text" not in first["items"][0]
    print(f"records={len(records)} rows={len(index.rows)} browse_build_ms={browse_build_ms:.1f} "
          f"matrix_build_ms={build_ms:.1f} "
          f"first_page_ms={first_ms:.2f} filter_ms={filter_ms:.2f} "
          f"first_page_bytes={wire_bytes} reverse_ms={reverse_ms:.2f} "
          f"cached_reverse_page_ms={cached_reverse_ms:.3f} reverse_owners={reverse['total']} "
          f"rows_returned={len(first['items'])} "
          f"full_snapshot_bytes={full_snapshot_bytes} catalog_bytes={catalog_bytes}")


if __name__ == "__main__":
    main()
