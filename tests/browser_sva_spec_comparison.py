"""Capture the SVA syntax comparison with an explicitly synthetic spec candidate."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread
from http.server import ThreadingHTTPServer

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from sael.verification.sva_adapter import inspect_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        project = Path(temporary) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        with ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            model = server.state.refresh()
            row = inspect_bytes(model.sources['ART-SVA'].path.read_bytes())['items'][0]
            c = row['components']
            candidate = dict(kind='assert', operator='|=>', antecedent=c['antecedent']['text'],
                             consequent=c['consequent']['text'], clock=c['clock']['text'],
                             disable_iff=None, sample_phase='preponed_sampled_values',
                             sourceAnchorRefs=['SYNTHETIC-SPEC'], checkpointRef='FIXTURE-FULL')
            path = project / 'analysis' / 'sva-attempts.json'
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(dict(snapshotId=model.snapshot_id, profileId=model.profile,
                instances=[dict(artifactId='ART-SVA', span=row['span'],
                                instance=dict(instanceRef='FIXTURE-A', kind='assert'),
                                specContract=candidate)])), encoding='utf8')
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        for theme in ('dark', 'light'):
                            page = browser.new_page(viewport=dict(width=1600, height=1000))
                            page.goto(f'http://127.0.0.1:{server.server_port}/')
                            page.locator('#spec .raw').first.wait_for(state='attached', timeout=60000)
                            if theme == 'light':
                                page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open = true')
                                page.locator('#theme').click()
                            page.locator('#aux-toggle').evaluate('e => e.click()')
                            page.locator('#sva-structure').evaluate('e => e.click()')
                            dialog = page.get_by_role('dialog', name='SVA 構造')
                            expect(dialog).to_be_visible()
                            dialog.locator('[data-file]').select_option('ART-SVA')
                            comparison = dialog.locator('[data-semantic-comparison="mismatch"]').first
                            expect(comparison).to_be_visible(timeout=60000)
                            expect(dialog.locator('[data-semantic-field="operator"][data-semantic-status="mismatch"]').first).to_be_visible()
                            expect(dialog.locator('[data-assertion-result="not_run"]').first).to_be_attached()
                            comparison.scroll_into_view_if_needed()
                            page.screenshot(path=str(args.out / f'sva-spec-fixture-{theme}.png'))
                            page.close()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
