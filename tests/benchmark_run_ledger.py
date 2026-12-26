"""SEC-011 synthetic recovery measurement, without an AI provider."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_ledger import RunLedger
from benchmark_task_planner import peak_rss_bytes


def run(pages):
    # Five obligations per page, grouped into 50-obligation tasks.
    expected = {f"T{i:05d}": {f"O{j:07d}" for j in range(i * 50, min((i + 1) * 50, pages * 5))}
                for i in range((pages * 5 + 49) // 50)}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ledger.sqlite3"
        ledger = RunLedger(path)
        try:
            start = time.perf_counter()
            ledger.create_plan("P", "digest", {t: dict(scope_digest="scope", obligations=sorted(keys))
                                               for t, keys in expected.items()})
            created = time.perf_counter() - start
            checkpoint = 0
            committed = set()
            for task, keys in expected.items():
                _, attempt, generation = ledger.lease("fixture", 0, 10, task_id=task)
                ledger.start(attempt, generation)
                selected = sorted(keys)[:40]
                ledger.stage_result(attempt, {k: "result" for k in selected})
                start = time.perf_counter()
                result = ledger.commit_result(attempt, generation)
                checkpoint += time.perf_counter() - start
                committed.update(result["committed"])
            task = next(iter(expected))
            ledger.requeue(task)
            ledger.lease("interrupted", 0, 1, task_id=task)
            ledger.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            ledger.close()
        size = path.stat().st_size
        ledger = RunLedger(path)
        try:
            start = time.perf_counter()
            restored = ledger.restore()
            restore = time.perf_counter() - start
            start = time.perf_counter()
            report = ledger.recover(2, expected)
            recovery = time.perf_counter() - start
            remaining = {k for t in expected for k in ledger.remaining(t)}
            all_keys = set().union(*expected.values())
            assert remaining == all_keys - committed
            assert sum(len(x["remaining"]) for x in restored.values()) == len(remaining)
            rss = peak_rss_bytes()
            print(f"pages={pages} tasks={len(expected)} expected={len(all_keys)} committed={len(committed)} "
                  f"remaining={len(remaining)} create_s={created:.3f} checkpoint_total_s={checkpoint:.3f} "
                  f"restore_s={restore:.3f} recovery_s={recovery:.3f} db_MiB={size / 2**20:.1f} "
                  f"peak_rss_MiB={'n/a' if rss is None else f'{rss / 2**20:.1f}'} "
                  f"problems={len(report['problems'])}", flush=True)
        finally:
            ledger.close()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run(int(sys.argv[1]))
    else:
        for n in (500, 1000, 2000):
            subprocess.run([sys.executable, __file__, str(n)], check=True)
