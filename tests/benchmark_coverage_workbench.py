"""Synthetic SEC-025 snapshot, delta and drilldown benchmark."""
import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import coverage_workbench as wb
from benchmark_formal_workbench import rss_bytes


def run(pages):
    scope = dict(coverageScopeId="scope", snapshotId="s", profileId="p", generation=1, storeVersion=1,
        denominatorState="FIXED", documents=[dict(sourceId="d", revisionId="r", sha256="h")],
        units=[dict(unitRef=f"d:{i}", sourceId="d", decomposition="COMPLETE") for i in range(pages)],
        entries=[dict(entryId=f"E{i:06}", sourceId="d", unitRef=f"d:{i//10}", processingRole="PRIMARY",
                      processingState="PENDING") for i in range(pages*10)])
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp, ".sael", "coverage")
        folder.mkdir(parents=True)
        source = sqlite3.connect(folder / "source.sqlite3")
        source.execute("CREATE TABLE audit_events(scope_id,generation,version,event,entry_id)")
        source.execute("INSERT INTO audit_events VALUES ('scope',1,2,'ENTRY_CHANGED','E000000')")
        source.commit()
        source.close()
        call = lambda op, **p: wb.action(tmp, scope, op, "benchmark", "synthetic", p)
        sid = call("coverage-start", family="COV-003", axis="PROCESSED")["snapshotId"]
        while call("coverage-advance", snapshotId=sid, size=2000)["status"] == "BUILDING":
            pass
        built = time.perf_counter()
        scope["storeVersion"] = 2
        scope["entries"][0].update(processingState="COMPLETE", inputDigest="x", resultInputDigest="x")
        new = call("coverage-refresh", snapshotId=sid)["snapshotId"]
        updated = time.perf_counter()
        call("coverage-page", snapshotId=new)
        paged = time.perf_counter()
        verified = call("coverage-verify", snapshotId=new)["matches"]
        size = (folder / "metrics.sqlite3").stat().st_size
        return dict(pages=pages, members=pages*10, buildMs=round((built-start)*1000),
                    deltaMs=round((updated-built)*1000), pageMs=round((paged-updated)*1000, 3),
                    peakRssBytes=rss_bytes(), storageBytes=size, recomputeMatches=verified)


if __name__ == "__main__":
    for n in (500, 1000, 2000):
        print(json.dumps(run(n)), flush=True)
