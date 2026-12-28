"""Check independent status axes in the live requirement inspector."""
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    output = ROOT / 'evidence/browser/requirement-status-axes'
    output.mkdir(parents=True, exist_ok=True)
    with ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = ROOT / 'examples/sync_fifo'
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    for theme in ('dark', 'light'):
                        page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('#spec .raw').first.wait_for(state='attached', timeout=60000)
                        if theme == 'light':
                            page.locator('#theme').evaluate('e => e.click()')
                        page.locator('#jump').select_option('REQ-FIFO-002')
                        page.locator('#inspector-toggle').click()
                        axes = page.locator('#context-inspector .status-axis-list')
                        expect(axes.locator('dt')).to_have_count(9)
                        expect(axes.locator('dd').nth(2)).to_contain_text('UNKNOWN')
                        expect(axes.locator('dd').nth(8)).to_contain_text('UNKNOWN')
                        page.screenshot(path=str(output / f'{theme}.png'))
                        page.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()


if __name__ == '__main__':
    main()
