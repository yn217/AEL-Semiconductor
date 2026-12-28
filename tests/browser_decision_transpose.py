"""Exercise matrix transposition and fixed-condition denominators in the browser."""
from pathlib import Path
import sys
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            requests = []
            errors = []
            page.on('request', lambda request: requests.append(request.url) if '/api/v1/decision-preview?' in request.url else None)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url, wait_until='domcontentloaded', timeout=120000)
            page.locator('details:has(#decision-preview-open) > summary').click()
            page.locator('#decision-preview-open').click()
            dialog = page.get_by_role('dialog', name='決定表の候補評価')
            expect(dialog.locator('tbody td button').first).to_be_visible(timeout=30000)
            axis = dialog.locator('[data-axis]')
            value = dialog.locator('[data-value]')
            axis_id = axis.input_value()
            option = dialog.locator('#decision-values option').first.get_attribute('value')
            value.fill(option)
            dialog.locator('[data-add]').click()
            expect(dialog.locator('[role=status]')).to_contain_text('条件固定前の全組合せ', timeout=30000)
            dialog.locator('[data-clear]').click()
            dialog.locator('[data-matrix-toggle]').check()
            swap = dialog.locator('[data-matrix-transpose]')
            expect(swap).to_be_enabled(timeout=30000)
            row, col = dialog.locator('[data-matrix-row]'), dialog.locator('[data-matrix-col]')
            before = row.input_value(), col.input_value()
            button = dialog.locator('tbody td button').first
            button.click()
            selected = button.get_attribute('data-key')
            count = len(requests)
            swap.click()
            assert (row.input_value(), col.input_value()) == before[::-1]
            assert len(requests) == count, requests[count:]
            expect(dialog.locator('tbody button[aria-expanded=true]')).to_have_count(1)
            swap.click()
            assert (row.input_value(), col.input_value()) == before
            assert dialog.locator('tbody button[aria-expanded=true]').get_attribute('data-key') == selected
            output = ROOT / 'evidence/browser/decision-transpose'
            output.mkdir(parents=True, exist_ok=True)
            for theme in ('dark', 'light'):
                page.evaluate('(light) => document.body.classList.toggle("light", light)', theme == 'light')
                page.screenshot(path=str(output / (theme + '.png')))
            assert not errors, errors
        finally:
            browser.close()
    print('Decision matrix transpose: PASS')


if __name__ == '__main__':
    main()
