"""Synthetic journal integration benchmark; source adapters are stubbed."""
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import finding_workbench as wb
from benchmark_formal_workbench import rss_bytes


def run(pages):
    scope = dict(coverageScopeId="scope", snapshotId="s", profileId="p", generation=1, documents=[], entries=[])
    source = dict(kind="formal", digest="source", evidenceRefs=["e"])
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp, patch.object(wb, "upstream", return_value=source), \
            patch.object(wb, "bound_evidence", return_value={"e": {"quote": "synthetic"}}):
        Path(tmp, ".sael", "coverage").mkdir(parents=True)
        for i in range(pages):
            fid = f"F{i:06}"
            command = dict(action="ingest", findingId=fid, expectedRevisions={fid: 0}, source={}, evidence=[{}],
                candidate=dict(symptom="UNDEFINED_OUTPUT", causeCandidates=["GAP-004"], target="accept",
                               condition={"row": i//2}, searchManifestRef="pending"))
            p = wb.action(tmp, scope, "finding-preview", "author", "benchmark", dict(command=command))
            wb.action(tmp, scope, "finding-apply", "author", "benchmark", dict(command=command, previewDigest=p["previewDigest"]))
        integrated = time.perf_counter()
        dup = wb.action(tmp, scope, "finding-similar", "author", "benchmark", dict(findingId="F000000"))
        searched = time.perf_counter()
        wb.action(tmp, scope, "finding-page", "author", "benchmark", dict(offset=pages//2))
        paged = time.perf_counter()
        size = Path(tmp, ".sael", "coverage", "findings.sqlite3").stat().st_size
        return dict(pages=pages, candidates=pages, integrationMs=round((integrated-start)*1000),
                    duplicateQueryMs=round((searched-integrated)*1000, 3), duplicates=len(dup["ids"]),
                    pageMs=round((paged-searched)*1000, 3), peakRssBytes=rss_bytes(), storageBytes=size)


if __name__ == "__main__":
    for n in (500, 1000, 2000):
        print(json.dumps(run(n)), flush=True)
