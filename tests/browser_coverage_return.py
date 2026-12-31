"""Exercise dashboard-to-source navigation and return with a local API fixture."""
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
            page.set_content('<main></main>')
            page.add_style_tag(url=url.rstrip('/') + '/styles/style.css')
            page.evaluate("""async () => {
              const {setupCoverageDashboard}=await import('/services/coverage-dashboard.mjs')
              const button=document.createElement('button');document.body.append(button)
              const source=document.createElement('button');source.id='source-map-open';document.body.append(source)
              const request=async (url,options={})=>{
                if(url.includes('source-coverage-map'))return {ok:false,status:409,json:async()=>({message:'fixture'})}
                let data
                if(url.includes('coverage-resolution')){
                  const body=JSON.parse(options.body),op=body.operation
                  data=op==='residual'?{family:'COV-004',axis:'PROCESSED',fresh:true,denominatorState:'FIXED',
                    originalDenominator:1,approved:0,excluded:0,remaining:1,filteredCount:1,nextOffset:null,
                    items:[{id:'M1',states:{},refs:['O1'],refCount:1}]}:
                    op==='preview'?{targets:[{id:'M1',refs:['O1']}],skipped:[]}:
                    op==='assignment-preview'?{plan:body.payload,previewDigest:'token'}:
                    op==='assign'?{requestId:'R1'}:
                    op==='assignments'?{items:[{requestId:'R1',family:'COV-004',targets:['M1']}],nextOffset:null}:
                    op==='queue-preview'?{plan:{targets:['O1'],externalSend:false},previewDigest:'Q'}:
                    op==='queue'?{items:[{status:'QUEUED'}],externalSend:false}:{scopes:[]}
                }else if(url.includes('mode=overview'))data={snapshot:'S',profile:'P',cards:[{family:'COV-004',name:'Perspective',
                  snapshots:[{axis:'PROCESSED',state:'FIXED',status:'PUBLISHED',snapshotId:'M',stats:{numerator:0,denominator:1}}]}],scopes:[{scopeId:'C'}]}
                else data={state:'FIXED',denominator:1,wholeDenominator:1,remaining:1,filteredCount:1,items:[]}
                return {ok:true,json:async()=>({snapshotId:'S',data})}
              }
              const {setupSourceMap}=await import('/services/source-map.mjs')
              setupSourceMap(source,{request,snapshot:{snapshotId:'S'}})
              setupCoverageDashboard(button,{request,snapshot:{snapshotId:'S'}});button.id='test-open';button.click()
            }""")
            dashboard = page.get_by_role('dialog', name='網羅性ダッシュボード')
            dashboard.get_by_role('button', name='完了残件').click()
            dashboard.get_by_role('button', name='残件解消・版比較').click()
            target = dashboard.get_by_role('button', name='O1', exact=True)
            target.click()
            source_map = page.get_by_role('dialog', name='原文 Coverage Map')
            expect(source_map).to_be_visible()
            source_map.locator('[data-close]').click()
            expect(dashboard).to_be_visible()
            expect(target).to_be_focused()
            dashboard.get_by_label('M1 を選択').check()
            dashboard.get_by_role('button', name='再処理プレビュー', exact=False).click()
            dashboard.get_by_label('再処理担当者').fill('reviewer')
            dashboard.get_by_label('再処理理由').fill('check source')
            dashboard.get_by_role('button', name='割当内容を確認').click()
            expect(dashboard.get_by_role('button', name='割当を記録')).to_be_enabled()
            if output := os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(output)
                directory.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(directory / 'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory / 'light.png'))
            dashboard.get_by_role('button', name='割当を記録').click()
            expect(dashboard.get_by_text('割当 R1', exact=False)).to_be_visible()
            dashboard.get_by_role('button', name='割当履歴').click()
            dashboard.get_by_role('button', name='割当対象の根拠を表示').click()
            expect(dashboard.get_by_role('button', name='O1', exact=True).last).to_be_visible()
            dashboard.get_by_role('button', name='観点再処理キューの内容を確認').click()
            expect(dashboard.get_by_role('button', name='確認した対象をキューに登録')).to_be_enabled()
            if output := os.environ.get('SAEL_QUEUE_EVIDENCE'):
                directory = Path(output)
                directory.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(directory / 'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory / 'light.png'))
            dashboard.get_by_role('button', name='確認した対象をキューに登録').click()
            expect(dashboard.get_by_text('QUEUED', exact=False)).to_be_visible()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
