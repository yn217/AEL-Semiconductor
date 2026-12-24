"""Check that every page of a long SVA anchor remains reachable."""
from browser_pattern_sections import fixture_server, sync_playwright
from pathlib import Path
import os


def main():
    with fixture_server(long_anchor=True) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 2560, 'height': 1440})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            page.locator('#compare-preset').select_option('spec-rtl')
            page.locator('details').filter(has=page.locator('#compare-pattern-toggle')).last.evaluate(
                'e => e.open = true')
            page.locator('#compare-pattern-toggle').click()
            compare = page.locator('#compare-patterns')
            compare.get_by_role('combobox', name='併記する検証パタン').select_option('VP-FIFO-003-03')
            compare.locator('[data-compare-cp="CP-01"]').click()
            nav = compare.locator('.compare-sva nav').first
            code = compare.locator('.compare-sva-code')
            nav.get_by_role('button', name='次へ').click()
            nav.get_by_role('button', name='次へ').click()
            assert 'L38' in nav.inner_text()
            code.locator('[data-source-line="45"]').wait_for()
            if os.environ.get('SAEL_UI_EVIDENCE'):
                output = Path(os.environ['SAEL_UI_EVIDENCE'])
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(output / 'dark.png'))
                page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open = true')
                page.locator('#theme').click()
                page.screenshot(path=str(output / 'light.png'))
            nav.get_by_role('button', name='前へ').click()
            assert 'L26' in nav.inner_text()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
