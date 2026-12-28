"""Scroll bursts should coalesce workspace snapshots and flush on page exit."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]
INSTRUMENT = """(() => {
  const stringify=JSON.stringify
  window.__workspaceSnapshots=0
  JSON.stringify=function(value,...args){
    if(value?.formatVersion===1&&value?.projectId&&value?.panes&&value?.paneRatios)
      window.__workspaceSnapshots++
    return stringify.call(this,value,...args)
  }
})()"""


def main():
    output = ROOT / 'evidence/browser/workspace-scroll-scale'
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
                    page.add_init_script(INSTRUMENT)
                    page.goto(url)
                    page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
                    if light:
                        menu = page.locator('details:has(#theme)')
                        menu.locator('summary').click(); page.locator('#theme').click()
                        if menu.evaluate('el => el.open'): menu.locator('summary').click()
                    page.locator('#jump').select_option('REQ-FIFO-003-A')
                    expect(page.locator('#spec mark').first).to_be_visible(timeout=30000)
                    result = page.evaluate("""() => {
                      const pane=document.querySelector('#spec')
                      window.__workspaceSnapshots=0
                      for(let i=0;i<100;i++){pane.scrollTop=i; pane.dispatchEvent(new Event('scroll'))}
                      return window.__workspaceSnapshots
                    }""")
                    assert result <= 1, f'{result} full workspace snapshots during a scroll burst'
                    page.wait_for_timeout(500)
                    settled = page.evaluate('() => window.__workspaceSnapshots')
                    assert 1 <= settled <= 3, f'Unexpected settled snapshot count: {settled}'
                    page.evaluate("""() => {window.__workspaceSnapshots=0
                      document.querySelector('#spec').dispatchEvent(new Event('scroll'))}""")
                    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
                    count = page.evaluate('() => window.__workspaceSnapshots')
                    assert 1 <= count <= 2, f'Pending scroll snapshot was not flushed: {count}'
                    saved = page.evaluate("""() => {
                      const key=Object.keys(localStorage).find(k=>k.startsWith('sael:workspace:')&&
                        JSON.parse(localStorage.getItem(k)||'{}').formatVersion===1)
                      return key?JSON.parse(localStorage.getItem(key)):null
                    }""")
                    assert saved and saved['filters']['selectionId'] == 'REQ-FIFO-003-A', saved
                    page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                    page.close()
            finally:
                browser.close()


if __name__ == '__main__':
    main()
