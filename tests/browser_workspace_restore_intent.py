"""Check pinned workspace restoration and cancellation after newer navigation."""
from pathlib import Path
import shutil
import os
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]
GUARD = """() => {
  const nativeFetch=window.fetch.bind(window)
  window.__held=[]
  window.fetch=(input,options)=>{
    const path=new URL(typeof input==='string'?input:input.url,location.href).pathname
    if(!sessionStorage.getItem('hold-source')||!path.startsWith('/api/lines/ART-SPEC/'))
      return nativeFetch(input,options)
    // Simulate a transport that completes after its caller cancelled.
    return new Promise((resolve,reject)=>{
      nativeFetch(input,{...options,signal:undefined}).then(response=>{
        window.__held.push(()=>resolve(response))
      },error=>window.__held.push(()=>reject(error)))
    })
  }
}"""


def main():
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 900})
                page.add_init_script('(' + GUARD + ')()')
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-002')
                page.locator('#pin').click()
                page.locator('#jump').select_option('REQ-FIFO-003')
                evidence = os.environ.get('SAEL_UI_EVIDENCE')
                if evidence:
                    output = Path(evidence)
                    output.mkdir(parents=True, exist_ok=True)
                    page.locator('#spec mark').first.wait_for()
                    page.screenshot(path=str(output / 'pinned-comparison-dark.png'))
                    menu = page.locator('details:has(#theme)')
                    if not menu.evaluate('el => el.open'):
                        menu.locator('summary').click()
                    page.locator('#theme').click()
                    if menu.evaluate('el => el.open'):
                        menu.locator('summary').click()
                    page.screenshot(path=str(output / 'pinned-comparison-light.png'))
                page.wait_for_function("""() => Object.keys(sessionStorage)
                  .filter(k=>k.startsWith('sael:workspace:v1:'))
                  .some(k=>{const f=JSON.parse(sessionStorage.getItem(k)).filters
                    return f?.selectionId==='REQ-FIFO-003'&&f?.pinnedId==='REQ-FIFO-002'})""")
                page.goto(url)
                expect(page.locator('#jump')).to_have_value('REQ-FIFO-003')
                expect(page.locator('#pin')).to_have_class(__import__('re').compile(r'\bon\b'))
                page.evaluate("() => sessionStorage.setItem('hold-source','1')")
                page.goto(url)
                page.wait_for_function('() => window.__held.length>0')
                page.evaluate("() => sessionStorage.removeItem('hold-source')")
                page.locator('#jump').select_option('REQ-FIFO-001')
                page.locator('#jump').select_option('REQ-FIFO-003')
                page.locator('#spec mark').first.wait_for()
                page.evaluate("""() => {
                  for(const callback of window.__held.splice(0).reverse())callback()
                }""")
                page.evaluate('() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
                expect(page.locator('#jump')).to_have_value('REQ-FIFO-003')
                expect(page.locator('#status')).to_contain_text('REQ-FIFO-003')
                expect(page.locator('#pin')).to_have_class(__import__('re').compile(r'\bon\b'))
            finally:
                browser.close()


if __name__ == '__main__':
    main()
