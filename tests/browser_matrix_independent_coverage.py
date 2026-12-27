"""Verify independent coverage and execution columns in the mixed fixture."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_matrix_independent_coverage import build_coverage_mixed
import serve


def main():
    with TemporaryDirectory() as directory:
        project = build_coverage_mixed(directory)
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 900})
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.locator('details:has(#matrix-open) > summary').click()
                page.locator('#matrix-open').click()
                dialog = page.get_by_role('dialog', name='検証マトリクス')
                dialog.get_by_role('searchbox').fill('OB-003-01-02')
                row = dialog.locator('tbody tr').filter(has_text='OB-003-01-02').first
                expect(row).to_contain_text('current FAIL', timeout=15000)
                row.get_by_text('1 件（要求単位）').click()
                expect(row).to_contain_text('run-mixed · ART-COV-MIX · bins 3/4 (75%)')
                expect(row).to_contain_text('観測未リンク')
                expect(row).not_to_contain_text('bins 4/4')
            finally:
                browser.close()
                server.shutdown()
                thread.join(timeout=5)


if __name__ == '__main__':
    main()
