"""Late interaction-draft responses must not override a newer selection."""
from pathlib import Path
import os
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]
HOLD = """() => {
  const fetchOriginal=window.fetch.bind(window)
  window.heldDrafts=[]
  window.fetch=(input,options)=>{
    // The draft lookup is mocked; use the base preview for its matrix response.
    if(typeof input==='string'&&input.startsWith('/api/v1/interaction-preview?')){
      const url=new URL(input,location.href);url.searchParams.delete('draft')
      return fetchOriginal(url.pathname+url.search,options)
    }
    if(typeof input!=='string'||!input.startsWith('/api/v1/interaction-draft?'))
      return fetchOriginal(input,options)
    return new Promise(resolve=>window.heldDrafts.push(value=>resolve(new Response(JSON.stringify(value),
      {status:200,headers:{'Content-Type':'application/json'}}))))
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
                page = browser.new_page()
                page.add_init_script('(' + HOLD + ')()')
                page.goto(url)
                page.locator('details:has(#interaction-preview-open) > summary').click()
                page.locator('#interaction-preview-open').click()
                dialog = page.get_by_role('dialog', name='動作組合せ候補')
                expect(dialog.locator('[data-left=READ][data-right=WRITE]')).to_be_visible(timeout=30000)
                evidence = os.environ.get('SAEL_UI_EVIDENCE')
                if evidence:
                    output = Path(evidence)
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(output / 'interaction-dark.png'))
                    dialog.locator('[data-close]').click()
                    menu = page.locator('details:has(#theme)')
                    if not menu.evaluate('el => el.open'):
                        menu.locator('summary').click()
                    page.locator('#theme').click()
                    if menu.evaluate('el => el.open'):
                        menu.locator('summary').click()
                    page.locator('details:has(#interaction-preview-open) > summary').click()
                    page.locator('#interaction-preview-open').click()
                    expect(dialog.locator('[data-left=READ][data-right=WRITE]')).to_be_visible(timeout=30000)
                    page.screenshot(path=str(output / 'interaction-light.png'))
                draft = dialog.locator('[data-draft-view]')
                draft.check()
                page.wait_for_function('() => heldDrafts.length===1')
                draft.uncheck()
                draft.check()
                page.wait_for_function('() => heldDrafts.length===2')
                page.evaluate('() => heldDrafts[0]({stale:true})')
                page.evaluate('() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
                expect(draft).to_be_checked()
                page.evaluate('() => heldDrafts[1]({revision:1,stale:false})')
                expect(dialog.locator('[data-gaplist]')).to_be_hidden()
            finally:
                browser.close()


if __name__ == '__main__':
    main()
