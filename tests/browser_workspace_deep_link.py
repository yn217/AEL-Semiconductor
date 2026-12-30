"""GUI-006: stale deep links must not silently select a different revision."""
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = ROOT / 'examples/sync_fifo'
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page()
                    page.goto(f'http://127.0.0.1:{server.server_port}/#rev=OLD&req=REQ-FIFO-002')
                    expect(page.locator('#notice')).to_contain_text('スナップショットと異なります')
                    expect(page.locator('#selection-context')).not_to_contain_text('REQ-FIFO-002')
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
