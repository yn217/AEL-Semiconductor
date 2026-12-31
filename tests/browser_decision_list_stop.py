"""Exercise list-range evaluation, stop, late response and resume in the Workbench."""
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '*.sqlite3'))
        path = project / 'analysis/decision-table-preview.json'
        table = json.loads(path.read_text(encoding='utf8'))
        table['axes'].append(dict(id='scenario', partitions=[dict(id=f's{i}') for i in range(9)]))
        path.write_text(json.dumps(table), encoding='utf8')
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
                        held, starts = [], []

                        def intercept(route):
                            query = parse_qs(urlparse(route.request.url).query)
                            if query.get('size') == ['100']:
                                start = query['start'][0]
                                starts.append(start)
                                if start == '100' and not held:
                                    held.append(route)
                                    return
                            route.continue_()

                        page.route('**/api/v1/decision-preview?*', intercept)
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details:has(#decision-preview-open) > summary').click()
                        page.locator('#decision-preview-open').click()
                        dialog = page.get_by_role('dialog', name='決定表の候補評価')
                        status = dialog.locator('[data-scan-status]')
                        expect(dialog.locator('tbody tr').first).to_be_visible(timeout=30000)
                        expect(status).to_contain_text('対象 216 件')
                        dialog.locator('[data-scan-start]').click()
                        expect(status).to_contain_text('評価済み 1–100 · 未評価 101–216', timeout=30000)
                        for _ in range(300):
                            if held:
                                break
                            page.wait_for_timeout(100)
                        assert held
                        dialog.locator('[data-scan-stop]').click()
                        expect(status).to_contain_text('中断')
                        stopped = status.inner_text()
                        dialog.locator('[aria-label="決定表の範囲評価"] details summary').click()
                        expect(dialog.locator('[data-scan-rows]')).to_contain_text('wr_accept')
                        if destination := os.environ.get('SAEL_UI_EVIDENCE'):
                            out = Path(destination)
                            out.mkdir(parents=True, exist_ok=True)
                            for theme in ('dark', 'light'):
                                page.evaluate("theme => document.body.classList.toggle('light', theme === 'light')", theme)
                                page.screenshot(path=str(out / f'list-stop-{theme}.png'))
                        try:
                            held[0].continue_()
                        except Exception:
                            pass  # The browser may already have canceled the request.
                        page.wait_for_timeout(300)
                        assert status.inner_text() == stopped
                        dialog.locator('[data-scan-start]').click()
                        expect(status).to_contain_text('評価完了', timeout=30000)
                        dialog.locator('[data-scan-prev]').click()
                        expect(dialog.locator('[data-scan-rows]')).to_contain_text('wr_accept')
                        assert starts[:2] == ['0', '100'], starts
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
