"""Exercise the registered report preview in the local browser workbench."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src'), str(ROOT / 'tests/unit')]
from playwright.sync_api import sync_playwright
from browser_compare_scroll import local_server
from test_sta_cdc_text import setup


def main():
    raw = ('Rule: CDC01 Severity: warning Message: Unsynchronized crossing\nSource: fifo/wptr\n'
           'Destination: fifo/rptr\nSource Domain: write_clk\nDestination Domain: read_clk\n'
           'Crossing: fifo/wptr -> fifo/rptr\nWaiver: none\n\n'
           'Rule: CDC02 Severity: error Message: Reset crossing\nSource: fifo/reset\n')
    with TemporaryDirectory() as tmp:
        project, _, _ = setup(tmp, raw)
        with local_server(project) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                response = page.goto(url, wait_until='domcontentloaded', timeout=120000)
                assert response.ok, (response.status, page.locator('body').inner_text()[:500])
                page.locator('summary').filter(has_text='検証資料').click()
                try:
                    page.get_by_role('button', name='EDA 制約').click(timeout=15000)
                except Exception:
                    print('Browser errors:', errors, 'Body:', page.locator('body').inner_text()[:1200])
                    raise
                dialog = page.locator('.eda-dialog[open]')
                dialog.get_by_text('STA / CDC 原報告プレビュー').click()
                dialog.locator('[data-sta-file]').select_option('ART-CDC')
                dialog.locator('[data-sta-format]').select_option('cdc-rule-subset')
                dialog.locator('[data-sta-tool]').fill('CDC fixture')
                dialog.locator('[data-sta-version]').fill('2.1')
                dialog.locator('[data-sta-digest]').fill('a' * 64)
                dialog.locator('[data-sta-open]').click()
                dialog.locator('[data-sta-rows] article').first.wait_for(timeout=30000)
                assert '2 件' in dialog.locator('[data-sta-status]').inner_text()
                assert 'write_clk' in dialog.locator('[data-sta-rows]').inner_text()
                dialog.get_by_role('button', name='報告原文 L1').click()
                dialog.locator('[data-sta-rows] pre').first.get_by_text('Rule: CDC01', exact=False).wait_for()
                output = ROOT / 'evidence/browser/sta-cdc-preview'
                output.mkdir(parents=True, exist_ok=True)
                for theme in ('dark', 'light'):
                    page.evaluate('(light) => document.body.classList.toggle("light", light)', theme == 'light')
                    dialog.evaluate('element => element.scrollTop = 0')
                    page.screenshot(path=str(output / (theme + '.png')))
                assert not errors, errors
            finally:
                browser.close()
    print('STA/CDC registered report preview: PASS')


if __name__ == '__main__':
    main()
