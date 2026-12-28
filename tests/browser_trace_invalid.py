"""Capture the review dock for a real dangling trace in an isolated project."""
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'evidence/browser/trace-invalid'


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        trace = project / '.sael/traces/TR-RTL-002.json'
        record = json.loads(trace.read_text(encoding='utf8'))
        record['to']['id'] = 'ART-MISSING'
        record['anchors'] = []
        trace.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf8')
        with local_server(project) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 900})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-002')
                page.locator('[data-trace-toggle]').click()
                page.locator('[data-trace-filter]').select_option('invalid')
                row = page.locator('#dock-links tbody button').first
                expect(row).to_have_text('TR-RTL-002')
                expect(page.locator('#dock-links tbody')).to_contain_text('未解決')
                row.click()
                expect(page.locator('[data-trace-detail]')).to_contain_text('無効')
                expect(page.locator('[data-trace-count]')).to_contain_text('無効')
                page.screenshot(path=str(OUTPUT / 'trace-invalid-dark.png'))
                menu = page.locator('details:has(#theme)')
                if not menu.evaluate('el => el.open'):
                    menu.locator('summary').click()
                page.locator('#theme').click()
                if menu.evaluate('el => el.open'):
                    menu.locator('summary').click()
                page.screenshot(path=str(OUTPUT / 'trace-invalid-light.png'))
                assert not errors, errors
            finally:
                browser.close()


if __name__ == '__main__':
    main()
