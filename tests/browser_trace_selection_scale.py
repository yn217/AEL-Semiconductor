"""Check bounded trace selection updates with a synthetic 100-row response."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / 'evidence/browser/trace-selection-scale'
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
                    def expand(route):
                        response = route.fetch()
                        data = response.json()
                        if data.get('items'):
                            original = data['items']
                            data['items'] = [dict(original[i % len(original)],
                                trace=dict(original[i % len(original)]['trace'], id=f'TR-SCALE-{i:03}')) for i in range(100)]
                            data['total'] = 100
                        route.fulfill(response=response, json=data)
                    page.route('**/trace-dock/*?*', expand)
                    page.goto(url)
                    page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
                    if light:
                        menu = page.locator('details:has(#theme)')
                        menu.locator('summary').click(); page.locator('#theme').click()
                        if menu.evaluate('el => el.open'): menu.locator('summary').click()
                    page.locator('#jump').select_option('REQ-FIFO-003-A')
                    page.evaluate("window.dispatchEvent(new CustomEvent('sael:trace-overflow',{detail:true}))")
                    page.locator('#trace-list-toggle').click()
                    buttons = page.locator('#dock-links tbody button[aria-pressed]')
                    expect(buttons).to_have_count(100, timeout=30000)
                    buttons.nth(0).click()
                    expect(buttons.nth(0)).to_have_attribute('aria-pressed', 'true')
                    page.evaluate("""() => {window.__changes=0
                      new MutationObserver(records=>window.__changes+=records.length).observe(
                        document.querySelector('#dock-links tbody'),{subtree:true,attributes:true,attributeFilter:['aria-pressed']})
                    }""")
                    reads = []
                    page.on('request', lambda r: reads.append(r.url) if '/trace-dock-sources/' in r.url else None)
                    buttons.nth(1).click()
                    expect(buttons.nth(1)).to_have_attribute('aria-pressed', 'true')
                    changes = page.evaluate('() => window.__changes')
                    assert changes <= 2, f'{changes} row attribute writes for one selection'
                    before = len(reads)
                    buttons.nth(1).click()
                    page.wait_for_timeout(150)
                    assert len(reads) == before, 'Repeated selection fetched sources again'
                    page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                    page.close()
            finally:
                browser.close()


if __name__ == '__main__':
    main()
