"""Check dense highlight indexing in Edge while exercising source navigation."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / 'evidence/browser/source-highlight-density'
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                measurements = []
                for light in (False, True):
                    page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                    page.goto(url)
                    page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
                    if light:
                        menu = page.locator('details:has(#theme)')
                        menu.locator('summary').click()
                        page.locator('#theme').click()
                        if menu.evaluate('el => el.open'): menu.locator('summary').click()
                    page.locator('#jump').select_option('REQ-FIFO-003-A')
                    expect(page.locator('#spec mark').first).to_be_visible(timeout=30000)
                    page.evaluate("window.dispatchEvent(new CustomEvent('sael:trace-overflow',{detail:true}))")
                    page.locator('#trace-list-toggle').click()
                    page.locator('#dock-links tbody button').first.click()
                    expect(page.locator('[data-trace-detail]')).to_contain_text('REQ-FIFO-003-A')
                    page.locator('[data-trace-detail]').get_by_role('button', name='対応範囲 ·', exact=False).click()
                    expect(page.locator('#rtl mark').first).to_be_visible(timeout=30000)
                    result = page.evaluate("""async () => {
                      const {buildHighlightIndex,highlightLinesInWindow}=await import('/rendering/span-index.js')
                      const anchors=Array.from({length:4000},(_,i)=>({snapshot:{span:{
                        startLine:4,startColumn:2*i+1,endLine:4,endColumn:2*i+2}}}))
                      anchors.push({snapshot:{span:{startLine:4,startColumn:8001,endLine:7,endColumn:1}}})
                      const index=buildHighlightIndex('RTL',anchors);let reads=0
                      index.items=new Proxy(index.items,{get(a,k){if(typeof k==='string'&&/^\\d+$/.test(k))reads++
                        return Reflect.get(a,k)}})
                      const started=performance.now()
                      let lines
                      for(let i=0;i<100;i++)lines=[...highlightLinesInWindow(index,4,8)]
                      return {reads,lines,elapsedMs:performance.now()-started,iterations:100}
                    }""")
                    assert result['lines'] == [4, 5, 6] and result['reads'] < 20000, result
                    measurements.append(result)
                    page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                    page.close()
                (output / 'measurements.json').write_text(json.dumps(measurements, indent=2), encoding='utf8')
            finally:
                browser.close()


if __name__ == '__main__':
    main()
