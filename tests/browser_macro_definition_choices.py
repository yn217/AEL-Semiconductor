"""Exercise explicit navigation when a macro has multiple compiler origins."""
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse
import os
import shutil

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '*.sqlite3*'))
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 900})

                def origins(route):
                    artifact = parse_qs(urlparse(route.request.url).query)['artifact'][0]
                    span = dict(startLine=2, startColumn=1, endLine=2, endColumn=2)
                    route.fulfill(json=dict(kind='macro-expanded-source', name='WIDTH',
                        expansionSpan=span,
                        origins=[dict(artifactId=artifact, **span),
                                 dict(artifactId=artifact, startLine=3, startColumn=1,
                                      endLine=3, endColumn=2)]))

                page.route('**/api/v1/sv-definition?*', origins)
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-003"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-003')
                page.locator('#right-kind').select_option('rtl')
                page.locator('#rtl .row').first.wait_for()
                page.locator('#rtl').focus()
                page.locator('#rtl').press('Alt+Enter')
                picker = page.get_by_role('dialog', name='RTL 定義へ移動')
                expect(picker).to_be_visible()
                for value in picker.locator('select').first.locator('option').evaluate_all(
                        '(options) => options.map(o=>o.value)'):
                    picker.locator('select').first.select_option(value)
                    if picker.locator('button[type=submit]').count():
                        break
                    if picker.get_by_role('button', name='定義へ移動').is_enabled():
                        break
                picker.get_by_role('button', name='定義へ移動').click()
                choices = page.get_by_role('dialog', name='マクロ定義の選択')
                expect(choices).to_be_visible()
                expect(choices.get_by_role('button')).to_have_count(3)
                evidence = os.environ.get('SAEL_UI_EVIDENCE')
                if evidence:
                    output = Path(evidence)
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(output / 'macro-choices-dark.png'))
                    page.evaluate("""() => {
                      document.querySelector('dialog[open][aria-label="マクロ定義の選択"]').close();
                      document.getElementById('theme').click();
                    }""")
                    page.locator('#rtl').focus()
                    page.locator('#rtl').press('Alt+Enter')
                    picker.get_by_role('button', name='定義へ移動').click()
                    expect(choices).to_be_visible()
                    page.screenshot(path=str(output / 'macro-choices-light.png'))
                choices.get_by_role('button').nth(1).click()
                expect(choices).to_have_count(0)
            finally:
                browser.close()


if __name__ == '__main__':
    main()
