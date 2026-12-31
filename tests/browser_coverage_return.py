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
                  const op=JSON.parse(options.body).operation
                  data=op==='residual'?{family:'COV-004',axis:'PROCESSED',fresh:true,denominatorState:'FIXED',
                    originalDenominator:1,approved:0,excluded:0,remaining:1,filteredCount:1,nextOffset:null,
                    items:[{id:'M1',states:{},refs:['O1'],refCount:1}]}:{scopes:[]}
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
            if output := os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(output)
                directory.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(directory / 'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory / 'light.png'))
        finally:
            browser.close()


if __name__ == '__main__':
    main()
