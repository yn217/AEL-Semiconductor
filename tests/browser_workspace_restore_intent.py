"""A delayed workspace scroll restore must not override a later A-B-A navigation."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]

GUARD = """() => {
  const timeout=window.setTimeout.bind(window)
  window.__restoreCallbacks=[];window.__restoreWrites=0;window.__checkingRestore=false
  window.setTimeout=(fn,delay,...args)=>{
    if(typeof fn==='function'&&fn.name==='restoreScroll'){
      window.__restoreCallbacks.push(()=>fn(...args));return 0
    }
    return timeout(fn,delay,...args)
  }
  const descriptor=Object.getOwnPropertyDescriptor(Element.prototype,'scrollTop')
  Object.defineProperty(Element.prototype,'scrollTop',{...descriptor,set(value){
    if(window.__checkingRestore&&this.id==='spec')window.__restoreWrites++
    return descriptor.set.call(this,value)
  }})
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
                page.wait_for_function("() => Object.keys(localStorage).some(k=>k.startsWith('sael:workspace:v1:'))")
                page.evaluate("""() => {
                  const key=Object.keys(localStorage).find(k=>k.startsWith('sael:workspace:v1:'))
                  const state=JSON.parse(localStorage.getItem(key))
                  state.filters.selectionId='REQ-FIFO-002'
                  state.panes[0].tabs=[{id:'ART-SPEC',snapshotId:state.context.snapshotId,
                    profileId:state.context.profileId,viewState:{scroll:{top:80,left:0}}}]
                  state.panes[0].activeTab='ART-SPEC'
                  localStorage.setItem(key,JSON.stringify(state))
                }""")
                page.goto(url)
                page.wait_for_function('() => window.__restoreCallbacks.length>0')
                expect(page.locator('#jump')).to_have_value('REQ-FIFO-002')
                page.locator('#jump').select_option('REQ-FIFO-003')
                page.locator('#jump').select_option('REQ-FIFO-002')
                page.locator('#spec mark').first.wait_for()
                page.evaluate("""() => {
                  window.__checkingRestore=true
                  for(const callback of window.__restoreCallbacks.splice(0))callback()
                  window.__checkingRestore=false
                }""")
                assert page.evaluate('() => window.__restoreWrites') == 0
                expect(page.locator('#jump')).to_have_value('REQ-FIFO-002')
            finally:
                browser.close()


if __name__ == '__main__':
    main()
