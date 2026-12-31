"""Verify that another tab's presentation preference requires explicit application."""
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import sys
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    import serve
    from playwright.sync_api import sync_playwright, expect
    with ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = ROOT / 'examples/sync_fifo'
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel='msedge', headless=True)
                try:
                    context = browser.new_context()
                    a, b = context.new_page(), context.new_page()
                    for page in (a, b):
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('#flow-specification:not([disabled])').wait_for(timeout=60000)
                    def settings(page):
                        page.locator('details:has(#project-open) > summary').click()
                        page.locator('#project-open').click()
                        return page.get_by_role('dialog', name='プロジェクトと表示設定')
                    first = settings(a)
                    first.locator('[data-migration-mode]').select_option('standard')
                    first.locator('[data-mode-apply]').click()
                    dialog = settings(b)
                    expect(dialog.locator('[data-apply-stored-mode]')).to_be_visible()
                    expect(dialog.locator('[data-migration-mode]')).to_have_value('guided')
                    if os.environ.get('SAEL_MIGRATION_EVIDENCE'):
                        folder = Path(os.environ['SAEL_MIGRATION_EVIDENCE'])
                        folder.mkdir(parents=True, exist_ok=True)
                        b.screenshot(path=str(folder / 'dark.png'))
                        b.locator('#theme').evaluate('e=>e.click()')
                        b.screenshot(path=str(folder / 'light.png'))
                    dialog.locator('[data-apply-stored-mode]').click()
                    expect(dialog.locator('[data-migration-mode]')).to_have_value('standard')
                    dialog.locator('[data-close]').click()
                    expect(b.locator('#engineering-categories')).not_to_be_visible()
                    dialog = settings(b)
                    dialog.locator('[data-rollback-mode]').click()
                    expect(dialog.locator('[data-mode-description]')).to_contain_text('standard → guided')
                    dialog.locator('[data-mode-apply]').click()
                    expect(b.locator('#engineering-categories')).to_be_visible()
                finally:
                    browser.close()
        finally:
            server.shutdown()


if __name__ == '__main__':
    main()
