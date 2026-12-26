"""SEC-017 synthetic comparison, two independently marked result sets."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmark_task_planner import peak_rss_bytes
import compare_workbench as compare
from run_workbench import key


def run(pages):
    entries = [dict(occurrenceId=f"O{i}", perspectiveId="P", perspectiveRevision=1) for i in range(pages)]
    tasks = [dict(taskId=p, passId=p, status="PLANNED", primary=entries, inputDigest=p) for p in ("A", "B")]
    shard = dict(plan=dict(planId="P", scopeDigest="S", snapshotId="V", profileId="F",
                           tasks=tasks, passes=[dict(passId=p) for p in ("A", "B")]),
                 occurrenceRefs={e["occurrenceId"]: dict(version="V", digest=e["occurrenceId"]) for e in entries})
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "compare.sqlite3"
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        try:
            db.executescript("CREATE TABLE results(task_id,key,attempt_id,digest,payload);"
                             "CREATE TABLE pass_attempts(attempt,body); CREATE TABLE saved(body);")
            for p in ("A", "B"):
                db.execute("INSERT INTO pass_attempts VALUES(?,?)", (p, json.dumps(dict(isolation=dict(blindInput=True)))))
                for i, e in enumerate(entries):
                    # Every tenth B result reverses the guard.
                    guard = dict(op="symbol", name="reset")
                    if p == "B" and i % 10 == 0:
                        guard = dict(op="not", args=[guard])
                    draft = dict(localDraftId="D", origin="EXPLICIT", statement="accept",
                        condition=guard, effect=dict(op="eq", args=[dict(op="symbol", name="accept"),
                            dict(op="literal", value=1)]), evidence=[dict(locatorRef=e["occurrenceId"], quote="rule")])
                    body = json.dumps(dict(outputRecord=dict(occurrenceId=e["occurrenceId"],
                                                              disposition="EXTRACTED", requirements=[draft])))
                    db.execute("INSERT INTO results VALUES(?,?,?,?,?)", (p, key(e), p, str(i), body))
            db.commit()
            ledger = SimpleNamespace(db=db)
            model = dict(kind="BOOLEAN_2STATE", signals=["reset", "accept"], approvedBy="fixture", assumptions=[])
            start = time.perf_counter()
            result = compare.evaluate(shard, ledger, "A", "B", model)
            elapsed = time.perf_counter() - start
            assert result["comparableCount"] == pages
            different = sum("DIF-006" in g["differences"] or "DIF-007" in g["differences"] for g in result["groups"])
            assert different == len(range(0, pages, 10))
            start = time.perf_counter()
            db.execute("INSERT INTO saved VALUES(?)", (json.dumps(result),))
            db.commit()
            saving = time.perf_counter() - start
        finally:
            db.close()
        size = path.stat().st_size
    rss = peak_rss_bytes()
    print(f"pages={pages} candidates={pages*2} pairs={pages} guard_differences={different} "
          f"compare_and_solver_s={elapsed:.2f} save_s={saving:.2f} db_MiB={size/2**20:.1f} "
          f"peak_rss_MiB={'n/a' if rss is None else f'{rss/2**20:.1f}'}", flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run(int(sys.argv[1]))
    else:
        for pages in (500, 1000, 2000):
            subprocess.run([sys.executable, __file__, str(pages)], check=True)
