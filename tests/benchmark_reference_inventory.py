"""SEC-019 synthetic indexed document reference inventory."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmark_task_planner import peak_rss_bytes
import reference_workbench as workbench
import reference_resolution as review


def run(pages):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / '.sael' / 'coverage'
        folder.mkdir(parents=True)
        path = folder / 'identity.sqlite3'
        db = sqlite3.connect(path)
        db.executescript('CREATE TABLE revisions(document_id,revision_id,source_hash,manifest_digest);'
            'CREATE TABLE occurrences(occurrence_id,document_id,revision_id,manifest_digest,kind,content_hash,text);'
            'CREATE INDEX occurrence_hash ON occurrences(occurrence_id,content_hash);'
            'CREATE INDEX document_revision ON occurrences(document_id,revision_id,manifest_digest);')
        db.execute('INSERT INTO revisions VALUES(?,?,?,?)', ('D', 'V', 'H', 'M'))
        for i in range(1, pages + 1):
            db.execute('INSERT INTO occurrences VALUES(?,?,?,?,?,?,?)',
                       (f'S{i}', 'D', 'V', 'M', 'SECTION', f'HS{i}', f'{i}. Section'))
            db.execute('INSERT INTO occurrences VALUES(?,?,?,?,?,?,?)',
                       (f'P{i}', 'D', 'V', 'M', 'PARAGRAPH', f'HP{i}', f'第 {i} 章を参照'))
        db.commit()
        db.close()
        scope = dict(documents=[dict(sourceId='D', revisionId='V', sha256='H')], entries=[])
        start = time.perf_counter()
        result = workbench.inventory(tmp, dict(plan=dict(scopeId='S'), occurrenceRefs={}), scope)
        indexing = time.perf_counter() - start
        assert len(result['edges']) == pages
        start = time.perf_counter()
        trace = review.trace_reviewed(result['edges'], 'P1')
        tracing = time.perf_counter() - start
        assert trace['frontier']
        start = time.perf_counter()
        stale = review.mark_stale(result['edges'], {'D': 'V2'})
        recheck = time.perf_counter() - start
        assert len(stale) == pages
        saved = Path(tmp) / 'inventory.sqlite3'
        db = sqlite3.connect(saved)
        db.execute('CREATE TABLE inventory(body TEXT)')
        db.execute('INSERT INTO inventory VALUES(?)', (json.dumps(result),))
        db.commit()
        db.close()
        size = saved.stat().st_size
    rss = peak_rss_bytes()
    print(f'pages={pages} edges={pages} inventory_s={indexing:.2f} trace_s={tracing:.3f} recheck_s={recheck:.3f} '
          f'inventory_MiB={size/2**20:.1f} peak_rss_MiB={"n/a" if rss is None else f"{rss/2**20:.1f}"}', flush=True)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        run(int(sys.argv[1]))
    else:
        for pages in (500, 1000, 2000):
            subprocess.run([sys.executable, __file__, str(pages)], check=True)
