"""Synthetic 1,000,000-candidate lazy-enumeration stress (docs/96 SYS-96-01, SCALE-D05).

Candidates come from a generator and are registered page by page into the candidate exploration
queue (exploration_queue.py). Only the queue layer is measured: no evaluation, no HTTP, no browser.
Usage: python tests/benchmark_exploration_candidates.py [--total N] [--page N] [--out FILE]
"""
import argparse
import json
import math
import os
import platform
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exploration_queue as q  # noqa: E402

NOW = '2026-12-22T00:00:00Z'


def candidates(total):
    for i in range(total):
        yield str(i), 'T-%08d' % i


def pct(values, p):
    s = sorted(values)
    return s[max(0, math.ceil(p * len(s)) - 1)]


def run(total, page, resume_at):
    tmp = tempfile.mkdtemp(prefix='cand-stress-')
    path = os.path.join(tmp, 'queue.db')
    conn = q.open_queue(path)
    q.create_run(conn, dict(runId='R1', projectId='P', snapshotId='S', profileId='F', planId='PL',
                            planRevision='1', inputDigest='d', total=str(total)), NOW)
    gen = candidates(total)
    lat, cursor, resumed = [], 0, False
    tracemalloc.start()
    t0 = time.perf_counter()
    while cursor < total:
        if not resumed and cursor >= resume_at:  # simulate an interrupted process: reopen and continue from the stored cursor
            conn.close()
            conn = q.open_queue(path)
            stored = int(conn.execute("SELECT next_ordinal FROM exploration_run WHERE run_id='R1'").fetchone()[0])
            assert stored == cursor, (stored, cursor)
            resumed = True
        items = [next(gen) for _ in range(min(page, total - cursor))]
        nxt = cursor + len(items)
        s = time.perf_counter()
        q.save_page(conn, 'R1', str(cursor), items, str(nxt), nxt == total, NOW)
        lat.append((time.perf_counter() - s) * 1000)
        cursor = nxt
    elapsed = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    prog = q.progress(conn, 'R1')
    rows = conn.execute('SELECT COUNT(*) FROM exploration_item WHERE run_id=?', ('R1',)).fetchone()[0]
    conn.close()
    size = os.path.getsize(path)
    for f in os.listdir(tmp):
        os.remove(os.path.join(tmp, f))
    os.rmdir(tmp)
    ok = rows == total and prog['exhausted'] and prog['remaining'] == '0' and prog['enumerated'] == str(total)
    return dict(
        profile=dict(total=total, pageSize=page, resumedAtOrdinal=resume_at, generator='synthetic T-%08d keys',
                     os=platform.platform(), python=platform.python_version(), cpus=os.cpu_count()),
        result=dict(ok=ok, rows=rows, pages=len(lat), elapsedSeconds=round(elapsed, 2),
                    pageMs=dict(p50=round(pct(lat, .5), 2), p95=round(pct(lat, .95), 2), max=round(max(lat), 2)),
                    peakPythonTracedBytes=peak, dbBytes=size, processRssBytes=None,
                    exhausted=prog['exhausted'], remaining=prog['remaining']),
        scope='queue registration only; no evaluation, HTTP or browser; synthetic keys, not real SoC candidates')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--total', type=int, default=1_000_000)
    ap.add_argument('--page', type=int, default=1000)
    ap.add_argument('--out')
    a = ap.parse_args()
    res = run(a.total, a.page, a.total // 2)
    text = json.dumps(res, indent=2, ensure_ascii=False)
    print(text)
    if a.out:
        Path(a.out).write_text(text + '\n', encoding='utf-8')
    sys.exit(0 if res['result']['ok'] else 1)
