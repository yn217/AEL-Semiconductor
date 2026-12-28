"""Scrolling one source pane should measure only that pane until layout changes."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / 'evidence/browser/source-location-scroll'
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
                    page.goto(url)
                    page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
                    if light:
                        menu = page.locator('details:has(#theme)')
                        menu.locator('summary').click(); page.locator('#theme').click()
                        if menu.evaluate('el => el.open'): menu.locator('summary').click()
                    result = page.evaluate("""async () => {
                      const {setupSourceLocations}=await import('/features/spec-rtl/source-location.mjs')
                      const host=document.createElement('div');host.style.cssText='position:fixed;left:0;top:0;z-index:-1'
                      document.body.append(host)
                      const panes={},views={},counts={spec:0,rtl:0}
                      for(const id of ['spec','rtl']){
                        const pane=panes[id]=document.createElement('div')
                        pane.style.cssText='height:100px;width:300px;overflow:auto'
                        for(let i=1;i<=100;i++){
                          const row=document.createElement('div');row.dataset.sourceLine=String(i)
                          row.textContent='Source line '+i;pane.append(row)
                        }
                        host.append(pane);views[id]={art:id,hash:'h',first:1,rows:Array(100)}
                      }
                      const locations=setupSourceLocations(panes,id=>{counts[id]++;return views[id]},()=>{})
                      for(const id of ['spec','rtl'])locations.set(id,{artifact:id,snapshot:{span:{
                        startLine:50,endLine:50,startColumn:1,endColumn:2}}})
                      const frame=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))
                      await frame();counts.spec=counts.rtl=0
                      panes.spec.scrollTop=30;panes.spec.dispatchEvent(new Event('scroll'))
                      await frame()
                      const scrolled={...counts}
                      counts.spec=counts.rtl=0;locations.schedule();await frame()
                      const layout={...counts}
                      locations.dispose();host.remove()
                      return {scrolled,layout}
                    }""")
                    assert result['scrolled']['spec'] > 0 and result['scrolled']['rtl'] == 0, result
                    assert result['layout']['spec'] > 0 and result['layout']['rtl'] > 0, result
                    page.locator('#jump').select_option('REQ-FIFO-003-A')
                    expect(page.locator('#spec mark').first).to_be_visible(timeout=30000)
                    page.evaluate("window.dispatchEvent(new CustomEvent('sael:trace-overflow',{detail:true}))")
                    page.locator('#trace-list-toggle').click()
                    page.locator('#dock-links tbody button').first.click()
                    expect(page.locator('[data-trace-detail]')).to_contain_text('REQ-FIFO-003-A')
                    page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                    page.close()
            finally:
                browser.close()


if __name__ == '__main__':
    main()
