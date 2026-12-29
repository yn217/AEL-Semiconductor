"""Inspect a synthetic BMC witness using the production witness renderer."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        try:
            page=browser.new_page(viewport={'width':1440,'height':900})
            page.goto(url,wait_until='domcontentloaded')
            page.evaluate("""async () => {
              const {renderBmcWitness}=await import('/features/verification-plan/formal-verification.mjs')
              const dialog=document.createElement('dialog');dialog.id='witness-fixture'
              const title=document.createElement('h2');title.textContent='BMC 反例 · 合成テスト'
              dialog.append(title);document.body.append(dialog)
              renderBmcWitness(document,dialog,{depth:2,witness:[{rd:0,empty:1},{rd:1,empty:1},{rd:1,empty:0}],
                modelCompletion:[{time:2,symbol:'rd'}]})
              dialog.showModal()
            }""")
            dialog=page.locator('#witness-fixture')
            expect(dialog).to_contain_text('前時点からの変化: empty')
            expect(dialog).to_contain_text('任意補完: rd')
            dialog.get_by_role('button',name='前の時点').click()
            expect(dialog).to_contain_text('前時点からの変化: rd')
            dialog.get_by_role('button',name='検出時点へ').click()
            if output:=os.environ.get('SAEL_UI_EVIDENCE'):
                directory=Path(output);directory.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(directory/'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory/'light.png'))
        finally:
            browser.close()


if __name__=='__main__':
    main()
