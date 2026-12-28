"""A matrix comparison and the render cycle share one requirement window."""
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from sael.server import browse


def main():
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        calls = []
        original = browse.BrowseIndex.window
        def window(index, requirement):
            if requirement == 'REQ-FIFO-003-A':
                calls.append(requirement)
                sleep(.3)
            return original(index, requirement)
        with patch.object(serve, 'EAGER_LIMIT', 0), patch.object(browse, 'WINDOW', 1), \
             patch.object(browse.BrowseIndex, 'window', window), \
             serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1440, 'height': 900})
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('#spec .raw, #spec .row').first.wait_for()
                        page.locator('details').filter(has=page.locator('#evidence-commands')).locator('summary').click()
                        page.locator('#matrix-open').click()
                        matrix = page.locator('#matrix')
                        matrix.locator('input[type=search]').fill('REQ-FIFO-003-A')
                        matrix.locator('tbody tr').filter(has_text='REQ-FIFO-003-A').first.get_by_role(
                            'button', name='仕様とパタンを比較').click()
                        expect(page.locator('#jump')).to_have_value('REQ-FIFO-003-A')
                        expect(page.locator('#verification .pattern-card.active')).to_have_count(1, timeout=30000)
                        assert len(calls) == 1, calls
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == '__main__':
    main()
