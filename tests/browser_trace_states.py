"""Check trace state filters and evidence details in the actual Workbench."""
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 900})
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-002')
                page.locator('[data-trace-toggle]').click()
                state = page.locator('[data-trace-filter]')
                for value in ('deferred', 'reproposed', 'all'):
                    state.select_option(value)
                    expect(state).to_have_value(value)
                row = page.locator('#trace-dock tbody button').first
                row.wait_for()
                row.click()
                expect(page.locator('[data-trace-detail]')).to_contain_text('関連付け理由')
                evidence = os.environ.get('SAEL_UI_EVIDENCE')
                if evidence:
                    output = Path(evidence)
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(output / 'trace-detail-dark.png'))
                    menu = page.locator('details:has(#theme)')
                    if not menu.evaluate('el => el.open'):
                        menu.locator('summary').click()
                    page.locator('#theme').click()
                    if menu.evaluate('el => el.open'):
                        menu.locator('summary').click()
                    page.screenshot(path=str(output / 'trace-detail-light.png'))
                page.get_by_role('button', name='成果物逆引き', exact=True).click()
                reverse = page.get_by_role('dialog', name='成果物から関連要求を逆引き')
                expect(reverse).to_contain_text('implementation')
                expect(reverse).to_contain_text('REQ-FIFO-002')
            finally:
                browser.close()


if __name__ == '__main__':
    main()
