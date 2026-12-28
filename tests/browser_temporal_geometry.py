"""Check declared temporal geometry in the local interaction workbench."""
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
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url, wait_until='domcontentloaded', timeout=120000)
            page.locator('summary').filter(has_text='仕様漏れ探索').click()
            page.locator('#interaction-preview-open').click()
            dialog = page.get_by_role('dialog', name='動作組合せ候補')
            dialog.locator('[data-left=READ][data-right=WRITE]').click(timeout=20000)
            dialog.locator('[data-kind=before]').click()
            dialog.get_by_role('button', name='OPC-FIFO-02', exact=False).first.click()
            dialog.get_by_text('動作ペアの時刻・transaction・資源を比較', exact=True).click()
            dialog.get_by_label('動作ペア A').select_option('R')
            dialog.get_by_label('動作ペア B').select_option('W')
            result = dialog.locator('[data-pair-result]')
            expect(result).to_contain_text('幾何条件を満たす')
            expect(result).to_contain_text('offset · 1–1')
            expect(result).to_contain_text('動作の意味・実行は未確認')
            output = ROOT / 'evidence/browser/temporal-geometry'
            output.mkdir(parents=True, exist_ok=True)
            for theme in ('dark', 'light'):
                page.evaluate('(light) => document.body.classList.toggle("light", light)', theme == 'light')
                page.screenshot(path=str(output / (theme + '.png')))
            assert not errors, errors
        finally:
            browser.close()
    print('Temporal geometry review: PASS')


if __name__ == '__main__':
    main()
