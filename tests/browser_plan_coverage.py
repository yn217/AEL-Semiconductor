"""Verify obligation-set coverage in the verification planning matrix."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url, wait_until='domcontentloaded', timeout=120000)
            page.locator('summary').filter(has_text='検証設計').click()
            page.locator('#verification-plan-open').click()
            dialog = page.locator('.verification-plan[open]')
            dialog.locator('[data-plan-total]').get_by_text('PROVISIONAL', exact=False).wait_for(timeout=30000)
            assert '計画' in dialog.locator('[data-plan-total]').inner_text()
            dialog.get_by_text('観点別の集合集計').click()
            assert 'FUNC' in dialog.locator('[data-plan-axes]').inner_text()
            cell = dialog.locator('tbody td button[title]').first
            cell.click()
            assert '分母' in dialog.locator('[data-detail]').inner_text()
            output = ROOT / 'evidence/browser/plan-coverage'
            output.mkdir(parents=True, exist_ok=True)
            for theme in ('dark', 'light'):
                page.evaluate('(light) => document.body.classList.toggle("light", light)', theme == 'light')
                dialog.evaluate('element => element.scrollTop = 0')
                page.screenshot(path=str(output / (theme + '.png')))
            assert not errors, errors
        finally:
            browser.close()
    print('Verification plan obligation coverage: PASS')


if __name__ == '__main__':
    main()
