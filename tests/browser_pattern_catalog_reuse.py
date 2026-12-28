"""Exercise overlapping catalog viewport rows with a synthetic 10,000-row result."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / 'evidence/browser/pattern-catalog-reuse'
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                for light in (False, True):
                    page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                    def catalog(route):
                        start = int(parse_qs(urlsplit(route.request.url).query).get('start', ['0'])[0])
                        items = [dict(id=f'VP-SCALE-{i:05}', title=f'Pattern {i}', method='simulation',
                            viewpoints=['timing'], profiles=['default'], preconditions=[], stimulus=[], expected=[],
                            lifecycle='draft', verification=dict(profileApplicable=True, verdict='unknown',
                            checkpointStates={'not_run': 1}, approvedImplementationLinks=0))
                            for i in range(start, min(start+50, 10000))]
                        route.fulfill(json=dict(items=items, total=10000, offset=start))
                    page.route('**/pattern-catalog/*?*', catalog)
                    page.goto(url)
                    page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
                    if light:
                        menu = page.locator('details:has(#theme)')
                        menu.locator('summary').click(); page.locator('#theme').click()
                        if menu.evaluate('el => el.open'): menu.locator('summary').click()
                    page.locator('#jump').select_option('REQ-FIFO-002')
                    page.locator('#pattern-catalog-open').click()
                    dialog = page.get_by_role('dialog', name='検証パタン一覧')
                    row = dialog.locator('[data-catalog-id="VP-SCALE-00005"]')
                    expect(row).to_be_visible(timeout=30000)
                    row.focus()
                    page.evaluate("""() => {
                      const d=document.querySelector('.pattern-catalog-dialog')
                      window.__oldRows=new Set(d.querySelectorAll('.catalog-row'))
                      window.__focused=document.activeElement
                      d.querySelector('.pattern-catalog-scroll').scrollTop=176
                    }""")
                    page.wait_for_timeout(250)
                    result = page.evaluate("""() => ({retained:[...document.querySelectorAll('.catalog-row')]
                      .filter(row=>window.__oldRows.has(row)).length,focused:document.activeElement===window.__focused})""")
                    assert result['retained'] >= 4, result
                    assert result['focused'], result
                    page.keyboard.press('ArrowDown')
                    expect(dialog.locator('[data-catalog-id="VP-SCALE-00006"]')).to_be_focused()
                    page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                    dialog.locator('.pattern-catalog-scroll').evaluate('el => {el.scrollTop=500000}')
                    expect(dialog.locator('.catalog-row').first).not_to_have_attribute('aria-rowindex', '2', timeout=30000)
                    assert dialog.locator('.catalog-row').count() < 50
                    page.close()
            finally:
                browser.close()


if __name__ == '__main__':
    main()
