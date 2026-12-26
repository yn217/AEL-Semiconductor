"""Live SEC-006 browser benchmark, 2000 synthetic pages with composite IP scopes."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import benchmark_million_candidates as bench
from benchmark_document_structure import peak_rss_bytes
from source_coverage_store import SourceCoverageStore


def run():
    from playwright.sync_api import sync_playwright
    pages, per_page = 2000, 50
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / 'project'
        shutil.copytree(bench.ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '__pycache__'))
        server, model = bench.build(project, tmp)
        try:
            units = [dict(unitRef=f'P{i}', sourceId='DOC', kind='pdf-page', decomposition='COMPLETE',
                          elementCount=per_page) for i in range(pages)]
            entries = [dict(entryId=f'O{i}', occurrenceId=f'O{i}', sourceId='DOC', unitRef=f'P{i//per_page}',
                            processingRole='PRIMARY', processingState='PENDING', disposition='UNKNOWN',
                            reviewState='PENDING') for i in range(pages*per_page)]
            scope = dict(coverageScopeId='BENCH', projectId=model.config['projectId'], snapshotId=model.snapshot_id,
                         profileId=model.profile, inventoryDigest='synthetic', decompositionDigest='synthetic',
                         policyVersion='bench', denominatorState='FIXED',
                         documents=[dict(sourceId='DOC', registration='REGISTERED')], units=units, entries=entries)
            folder = project / '.sael/coverage'
            folder.mkdir(parents=True, exist_ok=True)
            store = SourceCoverageStore(folder / 'source.sqlite3')
            start = time.perf_counter()
            try:
                store.save_scope(scope, 'benchmark', 'synthetic')
            finally:
                store.close()
            save_s = time.perf_counter() - start
            manifest = dict(coverageScopeId='BENCH', snapshotId=model.snapshot_id, profileId=model.profile,
                decompositionDigest='synthetic', scopes=[
                    dict(scopeId=f'S{i}', status='confirmed', confirmedBy='fixture',
                         ipKinds=['dma', 'axi', 'cdc'], profiles=['sync'],
                         occurrences=[e['occurrenceId'] for e in entries[i::20]]) for i in range(20)])
            (folder / 'ip-scopes.json').write_text(json.dumps(manifest), encoding='utf8')
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.locator('#ip-perspective-open').wait_for(state='attached')
                    page.get_by_text('仕様漏れ探索', exact=True).click()
                    start = time.perf_counter()
                    page.locator('#ip-perspective-open').click()
                    dialog = page.get_by_role('dialog', name='IP別抽出観点')
                    dialog.locator('tbody tr').first.wait_for()
                    first = time.perf_counter() - start
                    start = time.perf_counter()
                    dialog.locator('[data-pack]').select_option('IP-AXI')
                    dialog.locator('tbody tr').filter(has_text='IP-AXI').first.wait_for()
                    filtered = time.perf_counter() - start
                    start = time.perf_counter()
                    dialog.locator('[data-next]').click()
                    dialog.locator('[data-page]').filter(has_text='51–100').wait_for()
                    next_s = time.perf_counter() - start
                    return dict(pages=pages, elements=len(entries), ipScopes=20, ipKinds=['dma', 'axi', 'cdc'],
                                saveSeconds=round(save_s, 3), firstSeconds=round(first, 3),
                                filterSeconds=round(filtered, 3), nextSeconds=round(next_s, 3),
                                pythonPeakRssBytes=peak_rss_bytes())
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    print(json.dumps(run()))
