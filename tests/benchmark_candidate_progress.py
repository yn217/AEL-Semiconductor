"""Opt-in candidate progress benchmark. Synthetic SQLite rows, no evaluation or HTTP."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import combination_skeletons as skeletons
import exploration_queue as queue
from exploration_status import completion

NOW = '2026-01-01T00:00:00Z'


def legacy_completion(conn):
    # The former progress path fetched every ID and built a per-target dict.
    state = queue.progress(conn, 'R')
    rows = conn.execute('SELECT target_key,status,evaluation_status FROM exploration_item WHERE run_id=?', ('R',)).fetchall()
    statuses = {r['target_key']: r['status'] if r['status'] not in queue.DONE or r['evaluation_status'] == 'valid'
                else 'unknown' for r in rows}
    result = completion(int(state['total']), int(state['enumerated']), state['exhausted'], statuses,
                        budget_stopped=state['budgetExhausted'])
    return dict(result, cursor=state['enumerated'])


def measure(fn, samples):
    times = []
    for _ in range(samples):
        start = time.perf_counter()
        result = fn()
        times.append((time.perf_counter() - start) * 1000)
    tracemalloc.start()
    try:
        fn()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return dict(medianMs=round(statistics.median(times), 3), rawMs=[round(x, 3) for x in times],
                peakPythonBytes=peak), result


def run(total, samples, baseline):
    with tempfile.TemporaryDirectory() as tmp, closing(queue.open_queue(Path(tmp) / 'queue.db')) as conn:
        queue.create_run(conn, dict(runId='R', projectId='P', snapshotId='S', profileId='F', planId='PL',
                                    planRevision=1, inputDigest='d', total=str(total), budget=str(total)), NOW)
        states = [('queued', 'not_evaluated', 0), ('proposed', 'valid', 1), ('reviewed', 'valid', 1),
                  ('proposed', 'unknown', 1), ('blocked', 'unknown', 1)]
        def records():
            for i in range(total):
                status, evaluation, attempts = states[i % len(states)]
                yield ('R', 'T-' + str(i), str(i), status, attempts, evaluation)
        conn.execute('BEGIN')
        conn.executemany("INSERT INTO exploration_item(run_id,target_key,ordinal,status,revision,attempts,"
                         "evaluation_status,diagnostic_json) VALUES(?,?,?,?,1,?,?,'[]')", records())
        conn.execute("UPDATE exploration_run SET next_ordinal=?,exhausted=1 WHERE run_id='R'", (str(total),))
        conn.execute('COMMIT')
        current, result = measure(lambda: skeletons._progress(conn, 'R')['completion'], samples)
        previous = None
        if baseline:
            previous, old_result = measure(lambda: legacy_completion(conn), samples)
            if old_result != result:
                raise AssertionError('Completion mismatch')
        files = ['src/sael/combination/combination_skeletons.py', 'src/sael/core/exploration_queue.py',
                 'src/sael/analysis/exploration_status.py']
        return dict(total=total, samples=samples, python=platform.python_version(), os=platform.platform(),
                    current=current, formerMaterialization=previous, completion=result,
                    sourceSha256={p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in files},
                    scope='Synthetic local SQLite progress only. SQL still scans registered rows. No browser or HTTP.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--total', type=int, default=1_000_000)
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--baseline', action='store_true', help='Also materialize the former per-target mapping')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.total < 1 or args.samples < 1:
        parser.error('total and samples must be positive')
    output = json.dumps(run(args.total, args.samples, args.baseline), indent=2) + '\n'
    if args.out:
        args.out.write_text(output, encoding='utf8')
    print(output, end='')
