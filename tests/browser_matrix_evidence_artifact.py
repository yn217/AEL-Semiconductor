"""Capture the matrix in both themes after loading the reference project."""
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
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(folder) / 'fifo',
                                  ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.locator('#matrix-open').wait_for(state='attached')
                page.locator('#matrix-open').evaluate('(button) => button.click()')
                expect(page.locator('#matrix tbody tr').first).to_be_visible(timeout=30000)
                evidence = ROOT / 'evidence/browser/matrix-evidence-artifact'
                evidence.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(evidence / 'dark.png'))
                page.locator('#theme').evaluate('(button) => button.click()')
                page.screenshot(path=str(evidence / 'light.png'))
            finally:
                browser.close()
                server.shutdown()


if __name__ == '__main__':
    main()
