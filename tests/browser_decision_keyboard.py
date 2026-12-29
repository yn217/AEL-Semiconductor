"""DT-AT-08: exercise gap filtering and matrix navigation with the keyboard."""
import json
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
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.locator('details:has(#decision-preview-open) > summary').click()
                    page.locator('#decision-preview-open').click()
                    dialog = page.get_by_role('dialog', name='決定表の候補評価')
                    rows = dialog.locator('tbody tr[data-case-id]')
                    expect(rows.first).to_be_visible(timeout=30000)
                    gaps = dialog.locator('[data-gaps-only]')
                    gaps.focus()
                    page.keyboard.press('Space')
                    expect(gaps).to_be_checked()
                    expect(rows.first).to_be_visible()
                    first = rows.first.locator('td').nth(2)
                    first.focus()
                    page.keyboard.press('ArrowRight')
                    expect(rows.first.locator('td').nth(3)).to_be_focused()
                    page.keyboard.press('ArrowRight')
                    page.keyboard.press('Enter')
                    expect(dialog.locator('[data-detail]')).not_to_be_empty()
                    page.keyboard.press('Escape')
                    expect(dialog.locator('[data-detail]')).to_be_empty()
                    expect(dialog).to_be_visible()
                    gaps.focus()
                    page.keyboard.press('Space')
                    toggle = dialog.locator('[data-matrix-toggle]')
                    toggle.focus()
                    page.keyboard.press('Space')
                    expect(toggle).to_be_checked()
                    buttons = dialog.locator('tbody td > button[data-key]')
                    expect(buttons.first).to_be_visible(timeout=30000)
                    buttons.first.focus()
                    page.keyboard.press('ArrowRight')
                    expect(buttons.nth(1)).to_be_focused()
                    page.keyboard.press('Enter')
                    expect(buttons.nth(1)).to_have_attribute('aria-expanded', 'true')
                    page.keyboard.press('Escape')
                    expect(buttons.nth(1)).to_have_attribute('aria-expanded', 'false')
                    expect(buttons.nth(1)).to_be_focused()
                    evidence = dict(browser=f'msedge {browser.version}', fixture='examples/sync_fifo',
                                    checks=['gap filter', 'grid arrows and Enter', 'Escape',
                                            'matrix arrows and Enter', 'matrix Escape focus'])
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()
    (ROOT / 'evidence/browser/decision-keyboard.json').write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
