"""An implementation trace without a source range must not cover RTL."""
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'evidence/browser/matrix-unbound'


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        trace = project / '.sael/traces/TR-RTL-002.json'
        record = json.loads(trace.read_text(encoding='utf8'))
        record['anchors'] = []
        trace.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf8')
        with local_server(project) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                page.goto(url)
                page.locator('details:has(#matrix-open) > summary').click()
                page.locator('#matrix-open').click()
                matrix = page.locator('#matrix')
                matrix.get_by_role('searchbox').fill('REQ-FIFO-002')
                row = matrix.locator('tbody tr').filter(has_text='REQ-FIFO-002').first
                expect(row).to_contain_text('範囲未解決', timeout=15000)
                expect(row).not_to_contain_text('関連承認済み')
                row.locator('details summary').first.click()
                expect(row).to_contain_text('TR-RTL-002')
                page.screenshot(path=str(OUTPUT / 'matrix-unbound-dark.png'))
                page.keyboard.press('Escape')
                menu = page.locator('details:has(#theme)')
                if not menu.evaluate('el => el.open'):
                    menu.locator('summary').click()
                page.locator('#theme').click()
                if menu.evaluate('el => el.open'):
                    menu.locator('summary').click()
                page.locator('details:has(#matrix-open) > summary').click()
                page.locator('#matrix-open').click()
                expect(row).to_contain_text('範囲未解決')
                page.screenshot(path=str(OUTPUT / 'matrix-unbound-light.png'))
            finally:
                browser.close()


if __name__ == '__main__':
    main()
