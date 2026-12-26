"""Manual synthetic SEC-028 measurement with conservative fallback."""
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import change_workbench as change
from benchmark_formal_workbench import rss_bytes


def run(pages):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        folder = root / ".sael" / "coverage"
        folder.mkdir(parents=True)
        db = sqlite3.connect(folder / "identity.sqlite3")
        db.executescript("""
          CREATE TABLE occurrences(occurrence_id TEXT PRIMARY KEY,source_id,content_hash,norm_hash,locator,context_hash,kind,text);
          CREATE TABLE lineage(from_occurrence,to_occurrence,relation,decision,supersedes);
        """)
        old_entries, new_entries = [], []
        for i in range(pages * 17):
            for rev, entries in ((1, old_entries), (2, new_entries)):
                oid, sid = f"o{rev}:{i}", f"s:{i}"
                content = "changed" if rev == 2 and i < 17 else "same"
                db.execute("INSERT INTO occurrences VALUES (?,?,?,?,?,?,?,?)",
                    (oid, sid, content, content, str(i), "ctx", "TEXT", content))
                entries.append(dict(entryId=oid, occurrenceId=oid, elementId=sid, sourceId="doc"))
        db.commit()
        db.close()
        def scope(gen, entries):
            return dict(coverageScopeId="scope", projectId="project", snapshotId=f"r{gen}", profileId="p",
                generation=gen, inventoryDigest=f"i{gen}", decompositionDigest=f"d{gen}",
                documents=[dict(sourceId="doc", revisionId=f"r{gen}", sha256=f"h{gen}")], entries=entries)
        old, new = scope(1, old_entries), scope(2, new_entries)
        with patch.object(change, "old_scope", return_value=old):
            call = lambda op, **p: change.action(root, new, op, "a", "benchmark", p)
            start = time.perf_counter()
            pid = call("change-build", oldGeneration=1)["planId"]
            built = time.perf_counter()
            while call("change-step", planId=pid)["frontier"]:
                pass
            explored = time.perf_counter()
            while not call("change-finalize", planId=pid, limit=1000)["complete"]:
                pass
            done = time.perf_counter()
        print(f"{pages} pages / {pages*17} entries: build {built-start:.3f}s, "
              f"frontier {explored-built:.3f}s, manifest {done-explored:.3f}s, "
              f"RSS {rss_bytes()/1024**2:.1f} MiB, store {sum(p.stat().st_size for p in folder.glob('*.sqlite3'))/1024**2:.1f} MiB")


if __name__ == "__main__":
    for pages in (500, 1000, 2000):
        run(pages)
