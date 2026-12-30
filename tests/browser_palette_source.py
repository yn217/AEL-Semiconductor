"""Exercise keyboard navigation from the command palette to global source search."""
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import sys
import os

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = ROOT / 'examples/sync_fifo'
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page()
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.locator('#spec .raw').first.wait_for(state='attached', timeout=60000)
                    page.keyboard.press('Control+k')
                    palette = page.get_by_role('dialog', name='検索と操作')
                    expect(palette).to_be_visible()
                    palette.get_by_role('searchbox').fill('左右・上下分割')
                    layout = palette.get_by_role('button', name='左右・上下分割を切り替える', exact=False)
                    expect(layout).to_be_enabled()
                    if os.environ.get('SAEL_PALETTE_SCREENSHOT_DIR'):
                        directory = Path(os.environ['SAEL_PALETTE_SCREENSHOT_DIR'])
                        directory.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(directory / 'commands-dark.png'))
                        page.locator('#theme').evaluate('e => e.click()')
                        page.screenshot(path=str(directory / 'commands-light.png'))
                        page.locator('#theme').evaluate('e => e.click()')
                    layout.click()
                    expect(palette).not_to_be_visible()
                    page.keyboard.press('Control+k')
                    expect(palette).to_be_visible()
                    palette.locator('[data-scope]').select_option('components')
                    palette.get_by_role('searchbox').fill('sync_fifo')
                    component = palette.get_by_role('button', name='CMP-FIFO', exact=False)
                    expect(component).to_be_visible(timeout=15000)
                    palette.locator('[data-close]').click()
                    page.keyboard.press('Control+p')
                    expect(palette.locator('[data-scope]')).to_have_value('components')
                    expect(palette.get_by_role('searchbox')).to_have_value('sync_fifo')
                    expect(component).to_be_visible(timeout=15000)
                    if os.environ.get('SAEL_PALETTE_SCREENSHOT_DIR'):
                        directory = Path(os.environ['SAEL_PALETTE_SCREENSHOT_DIR'])
                        directory.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(directory / 'components-dark.png'))
                        page.locator('#theme').evaluate('e => e.click()')
                        page.screenshot(path=str(directory / 'components-light.png'))
                    palette.locator('[data-scope]').select_option('all')
                    palette.get_by_role('searchbox').fill('原文を検索')
                    page.keyboard.press('ArrowDown')
                    expect(palette.get_by_role('button', name='プロジェクト全体の原文を検索', exact=False)).to_be_focused()
                    page.keyboard.press('Enter')
                    try:
                        expect(page.get_by_role('dialog', name='全体原文検索')).to_be_visible(timeout=5000)
                    except AssertionError:
                        raise AssertionError(ascii(errors) + ' notice=' + ascii(page.locator('#notice').inner_text())) from None
                finally:
                    browser.close()
        finally:
            server.shutdown()


if __name__ == '__main__':
    main()
