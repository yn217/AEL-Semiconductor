"""Check candidate cell differences in the real Workbench on an isolated project."""
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '*.sqlite3'))
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page()
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details:has(#decision-preview-open) > summary').click()
                        page.locator('#decision-preview-open').click()
                        dialog = page.get_by_role('dialog', name='決定表の候補評価')
                        expect(dialog.locator('tbody tr').first).to_be_visible(timeout=30000)
                        with page.expect_response(lambda r: '/api/v1/decision-draft?' in r.url) as response:
                            dialog.locator('[data-edit]').click()
                        response = response.value
                        draft = response.json()
                        rule = next(r for r in draft['table']['rules'] if
                                    r['expectations'].get('wr_accept', {}).get('kind') == 'literal')
                        value = rule['expectations']['wr_accept']['value']
                        value['value'] = '1' if value['value'] == '0' else '0'
                        headers = {'X-SAEL-Session': response.request.headers['x-sael-session'],
                                   'X-SAEL-Confirm': 'yes', 'Origin': response.url.split('/api/')[0]}
                        saved = page.request.post(response.url.split('/api/')[0] + '/api/v1/decision-draft',
                                                  headers=headers, data=dict(snapshotId=draft['snapshotId'],
                                                  baseDigest=draft['baseDigest'], revision=draft['revision'],
                                                  table=draft['table'], reason='Compare output candidates', rebase=False))
                        assert saved.ok, saved.text()
                        page.get_by_role('dialog', name='決定表のローカル候補編集').locator('[data-close]').click()
                        dialog.locator('[data-diff]').click()
                        diff = page.get_by_role('dialog', name='決定表候補の差分')
                        section = diff.locator('details').filter(has=page.locator('summary', has_text='同一条件の出力候補差分')).first
                        expect(section).to_be_visible()
                        section.locator('summary').first.click()
                        section.locator('details summary').first.click()
                        expect(section).to_contain_text('wr_accept')
                        if destination := os.environ.get('SAEL_UI_EVIDENCE'):
                            output = Path(destination)
                            output.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(output / 'decision-cell-diff-dark.png'))
                            diff.locator('[data-close]').click()
                            dialog.locator('[data-close]').click()
                            menu = page.locator('details:has(#theme)')
                            if not menu.evaluate('el => el.open'):
                                menu.locator('summary').click()
                            page.locator('#theme').click()
                            if menu.evaluate('el => el.open'):
                                menu.locator('summary').click()
                            page.locator('details:has(#decision-preview-open) > summary').click()
                            page.locator('#decision-preview-open').click()
                            dialog.locator('[data-diff]').click()
                            expect(diff).to_be_visible()
                            section.locator('summary').first.click()
                            section.locator('details summary').first.click()
                            page.screenshot(path=str(output / 'decision-cell-diff-light.png'))
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
