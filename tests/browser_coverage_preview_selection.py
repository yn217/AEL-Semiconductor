"""A late coverage preview must not describe a changed selection."""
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
              const {mountCoverageResolution}=await import('/features/coverage/coverage-resolution.mjs')
              const dialog=document.createElement('dialog');dialog.id='coverage-fixture'
              dialog.style.cssText='width:75vw;max-height:85vh;overflow:auto'
              document.body.append(dialog)
              mountCoverageResolution(dialog,{metricId:'M',binding:'B',api:async (op,args)=>{
                if(op==='preview')return new Promise(resolve=>window.finishPreview=()=>resolve({
                  targets:args.ids.map(id=>({id,refs:[]})),skipped:[]}))
                return {family:'Verification',axis:'plan',fresh:true,denominatorState:'KNOWN',
                  originalDenominator:2,approved:0,excluded:0,remaining:2,filteredCount:2,
                  items:['A','B'].map(id=>({id,states:{},refs:[],refCount:0}))}
              }})
              dialog.showModal()
            }""")
            dialog=page.locator('#coverage-fixture')
            dialog.get_by_label('A を選択').check()
            dialog.get_by_role('button',name='再処理プレビュー',exact=False).click()
            dialog.get_by_label('B を選択').check()
            page.evaluate('() => window.finishPreview()')
            expect(dialog.get_by_text('再処理候補 · 未実行')).to_have_count(0)
            expect(dialog.get_by_role('button',name='再処理プレビュー',exact=False)).to_contain_text('2/200')
            dialog.locator('select').first.select_option('unapproved')
            expect(dialog.get_by_label('A を選択')).not_to_be_checked()
            expect(dialog.get_by_role('button',name='再処理プレビュー',exact=False)).to_be_disabled()
            if output:=os.environ.get('SAEL_UI_EVIDENCE'):
                directory=Path(output);directory.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(directory/'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory/'light.png'))
        finally:
            browser.close()


if __name__=='__main__':
    main()
