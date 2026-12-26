"""SEC-018 synthetic source-first review plan and structural validation."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmark_task_planner import peak_rss_bytes
import extraction_review as review
import review_workbench as workbench


def run(pages):
    expected = [dict(occurrenceId=f'O{i}', perspectiveId='P', revision=1) for i in range(pages)]
    shard = dict(plan=dict(scopeDigest='S', snapshotId='V', profileId='P', expected=expected))
    policy = dict(policyVersion='1', modes=['REVERSE_REVIEW', 'BLIND_REVIEW'],
                  perspectives=list(review.PERSPECTIVES))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'ledger.sqlite3'
        db = sqlite3.connect(path, isolation_level=None)
        try:
            db.execute('CREATE TABLE results(task_id,key,digest)')
            start = time.perf_counter()
            plan = workbench.create_plan(db, shard, policy, 'fixture')
            planning = time.perf_counter() - start
            assert len(plan['obligations']) == pages * 60
            start = time.perf_counter()
            for ob in plan['obligations']:
                result = dict(reviewObligationId=ob['reviewObligationId'], mode=ob['mode'],
                    occurrenceId=ob['occurrenceId'], reviewPerspectiveId=ob['reviewPerspectiveId'],
                    inputDigest='fixture', result='NO_FINDING', findings=[], checkedTargets=['fixture'],
                    method='fixture', evidenceRefs=['source'], limitations='synthetic')
                assert not review.validate_result(result, {ob['reviewObligationId']: ob},
                                                  {ob['reviewObligationId']: 'fixture'}, {'source'})
            checking = time.perf_counter() - start
            assert db.execute('SELECT count(*) FROM gap_review_plans').fetchone()[0] == 1
        finally:
            db.close()
        size = path.stat().st_size
    rss = peak_rss_bytes()
    print(f'pages={pages} obligations={pages*60} plan_and_save_s={planning:.2f} '
          f'validate_s={checking:.2f} db_MiB={size/2**20:.1f} '
          f'peak_rss_MiB={"n/a" if rss is None else f"{rss/2**20:.1f}"}', flush=True)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        run(int(sys.argv[1]))
    else:
        for pages in (500, 1000, 2000):
            subprocess.run([sys.executable, __file__, str(pages)], check=True)
