"""Measure live SEC-005 Workbench navigation on synthetic page-sized scopes.

Each child runs its own server and Edge browser. RSS is the Python process peak;
browser process memory is excluded. Timing includes Playwright interaction.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import benchmark_million_candidates as bench
from benchmark_document_structure import peak_rss_bytes
from benchmark_extraction_perspectives import fixture
from source_coverage_store import SourceCoverageStore


def run(pages):
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / 'project'
        shutil.copytree(bench.ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '__pycache__'))
        server, model = bench.build(project, tmp)
        try:
            occurrences = fixture(pages)
            units = [dict(unitRef=f'P{i}', sourceId='DOC', kind='pdf-page', decomposition='COMPLETE',
                          elementCount=5) for i in range(pages)]
            entries = [dict(entryId=o['occurrenceId'], occurrenceId=o['occurrenceId'], sourceId='DOC',
                            unitRef=f'P{i//5}', processingRole='PRIMARY', processingState='PENDING',
                            disposition='UNKNOWN', reviewState='PENDING', chapter=o['chapter'], ip=o['ip'])
                       for i, o in enumerate(occurrences)]
            scope = dict(coverageScopeId='BENCH', projectId=model.config['projectId'], snapshotId=model.snapshot_id,
                         profileId=model.profile, inventoryDigest='synthetic-inventory',
                         decompositionDigest='synthetic-structure', policyVersion='bench-1',
                         denominatorState='FIXED', documents=[dict(sourceId='DOC', registration='REGISTERED')],
                         units=units, entries=entries)
            db = project / '.sael/coverage/source.sqlite3'
            db.parent.mkdir(parents=True, exist_ok=True)
            store = SourceCoverageStore(db)
            start = time.perf_counter()
            try:
                store.save_scope(scope, 'benchmark', 'synthetic')
            finally:
                store.close()
            save_s = time.perf_counter() - start
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.locator('#source-perspective-open').wait_for(state='attached')
                    page.get_by_text('仕様漏れ探索', exact=True).click()
                    start = time.perf_counter()
                    page.locator('#source-perspective-open').click()
                    dialog = page.get_by_role('dialog', name='原文×抽出観点')
                    dialog.locator('tbody button').first.wait_for()
                    first = time.perf_counter() - start
                    start = time.perf_counter()
                    dialog.locator('[data-next]').click()
                    dialog.locator('[data-page]').filter(has_text='61–120').wait_for()
                    next_s = time.perf_counter() - start
                    start = time.perf_counter()
                    dialog.locator('[data-perspective]').select_option('PER-013')
                    dialog.locator('[data-page]').filter(has_text='1–60').wait_for()
                    filter_s = time.perf_counter() - start
                    return dict(pages=pages, elements=len(entries), obligations=len(entries)*30,
                                saveSeconds=round(save_s, 4), firstSeconds=round(first, 4),
                                nextSeconds=round(next_s, 4), filterSeconds=round(filter_s, 4),
                                pythonPeakRssBytes=peak_rss_bytes())
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pages', type=int)
    args = parser.parse_args()
    if args.pages:
        print(json.dumps(run(args.pages)))
    else:
        for count in (500, 1000, 2000):
            subprocess.run([sys.executable, __file__, '--pages', str(count)], check=True)
