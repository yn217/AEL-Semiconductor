"""GUI-006 S04: shared conditions follow a real decision-table cell selection."""
from pathlib import Path
import os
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
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.locator('details:has(#decision-preview-open) > summary').click()
                    page.locator('#decision-preview-open').click()
                    dialog = page.get_by_role('dialog', name='決定表の候補評価')
                    rows = dialog.locator('tbody tr[data-case-id]')
                    expect(rows.first).to_be_visible(timeout=30000)
                    sync = dialog.get_by_label('条件同期')
                    sync.check()
                    rows.first.locator('td').nth(2).click()
                    expect(page.locator('#selection-context')).to_contain_text(
                        rows.first.get_attribute('data-case-id'))
                    expect(dialog.get_by_role('button', name='共有条件で絞り込む')).to_be_enabled()
                    evidence = os.environ.get('SAEL_UI_EVIDENCE')
                    if evidence:
                        Path(evidence).mkdir(parents=True, exist_ok=True)
                        for theme in ('light', 'dark'):
                            page.evaluate("(theme) => document.body.classList.toggle('light', theme === 'light')", theme)
                            page.screenshot(path=str(Path(evidence) / f'condition-{theme}.png'))
                    sync.uncheck()
                    expect(page.locator('#selection-context')).not_to_contain_text(
                        rows.first.get_attribute('data-case-id'))
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
