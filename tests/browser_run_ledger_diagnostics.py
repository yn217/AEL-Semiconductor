"""Exercise paged ledger diagnostics with a synthetic attempt."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.goto(url, wait_until='domcontentloaded')
            page.evaluate("""async () => {
              const {renderRunLedger}=await import('/services/run-ledger-view.mjs')
              const host=document.createElement('dialog');host.id='ledger-fixture'
              host.style.cssText='width:70vw;max-height:80vh;overflow:auto'
              document.body.append(host)
              const heading=document.createElement('h2');heading.textContent='実行台帳 · 合成テスト'
              const content=document.createElement('div');host.append(heading,content)
              renderRunLedger(content,{initialized:true,state:'PARTIAL',
                attempts:[{attempt_id:'A1',state:'DONE'},{attempt_id:'A2',state:'DONE'}],
                structuredChecks:[{attempt:'A1',missing:[],diagnostics:[],
                  quarantined:Array.from({length:40},(_,i)=>({line:i,code:'Q'+i}))}]},'T1')
              host.showModal()
            }""")
            host = page.locator('#ledger-fixture')
            host.locator('select').first.select_option('attempts')
            host.get_by_role('button', name='A1', exact=False).click()
            host.get_by_role('button', name='次へ').last.click()
            expect(host).to_contain_text('Q39')
            if output := os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(output)
                directory.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(directory / 'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory / 'light.png'))
            host.get_by_role('button', name='A2', exact=False).click()
            expect(host.get_by_label('検証診断の種類')).to_have_count(0)
        finally:
            browser.close()


if __name__ == '__main__':
    main()
