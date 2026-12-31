"""Verify coverage residuals open the selected generated cell."""
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded")
            page.evaluate("""async () => {
              const {setupCoverageDashboard}=await import('/services/coverage-dashboard.mjs')
              document.body.replaceChildren()
              const opener=document.createElement('button');document.body.append(opener)
              const request=async (url,options={})=>{
                let data
                if(url.includes('coverage-resolution')){
                  const {operation,payload}=JSON.parse(options.body)
                  if(operation==='residual')data={family:'COV-015',axis:'DEFINED',fresh:true,
                    denominatorState:'FIXED',originalDenominator:1,approved:0,excluded:0,remaining:1,
                    filteredCount:1,nextOffset:null,items:[{id:'cell-3',states:{},refs:['run','3'],refCount:2}]}
                  else if(operation==='generated-cell'&&payload.memberId==='cell-3'&&payload.snapshotId==='M')
                    data={runId:'run',ordinal:'3',target:'read',cell:{definitionState:'UNDEFINED_CANDIDATE'}}
                  else throw Error('Unexpected operation')
                }else if(url.includes('mode=overview'))data={snapshot:'S',profile:'P',
                  cards:[{family:'COV-015',name:'Combination',snapshots:[{axis:'DEFINED',state:'FIXED',
                  status:'PUBLISHED',snapshotId:'M',stats:{numerator:0,denominator:1}}]}],scopes:[{scopeId:'C'}]}
                else data={state:'FIXED',denominator:1,wholeDenominator:1,remaining:1,filteredCount:1,items:[]}
                return {ok:true,json:async()=>({snapshotId:'S',data})}
              }
              setupCoverageDashboard(opener,{request,snapshot:{snapshotId:'S',profileId:'P'}});opener.click()
            }""")
            dashboard = page.get_by_role("dialog", name="網羅性ダッシュボード")
            dashboard.get_by_role("button", name="完了残件").click()
            dashboard.get_by_role("button", name="残件解消・版比較").click()
            dashboard.get_by_role("button", name="対象セルを表示").click()
            expect(dashboard.get_by_text('UNDEFINED_CANDIDATE', exact=False)).to_be_visible()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
