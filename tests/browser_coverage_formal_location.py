"""Check coverage-to-formal navigation with isolated API responses."""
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
              const {setupFormalVerification}=await import('/features/verification-plan/formal-verification.mjs')
              document.body.replaceChildren()
              const coverage=document.createElement('button'), formal=document.createElement('button')
              formal.id='formal-verification-open';document.body.append(coverage,formal)
              const model={modelDigest:'digest',total:60,completed:0,approximation:'EXACT',approval:null}
              const request=async (url,options={})=>{
                let data
                if(url.includes('formal-workbench')){
                  const body=JSON.parse(options.body), p=body.payload
                  if(body.operation==='scopes')data={scopes:[{scopeId:'C'}]}
                  else if(body.operation==='models')data={items:[model],next:null}
                  else if(body.operation==='locate'){
                    if(p.scopeId!=='C'||p.modelDigest!=='digest'||p.obligationId!=='F51')throw Error('wrong location')
                    data={model,index:51}
                  }else if(body.operation==='obligations')data={model,items:[{id:'F51',index:51,kind:'SAT',result:'NOT_RUN'}],next:null}
                  else if(body.operation==='inspect')data={model,obligation:{id:'F51',evidenceRefs:[]},
                    evidence:{},types:{},assumptions:[],result:null}
                  else throw Error(body.operation)
                }else if(url.includes('coverage-resolution')){
                  const op=JSON.parse(options.body).operation
                  data=op==='residual'?{family:'COV-019',axis:'DECIDED',fresh:true,denominatorState:'FIXED',
                    originalDenominator:1,approved:0,excluded:0,remaining:1,filteredCount:1,nextOffset:null,
                    workContext:{scopeId:'C',modelDigest:'digest'},items:[{id:'F51',states:{},refs:['E'],refCount:1}]}:{}
                }else if(url.includes('mode=overview'))data={snapshot:'S',profile:'P',
                  cards:[{family:'COV-019',name:'Formal',snapshots:[{axis:'DECIDED',state:'FIXED',
                    status:'PUBLISHED',snapshotId:'M',stats:{numerator:0,denominator:1}}]}],scopes:[{scopeId:'C'}]}
                else data={state:'FIXED',denominator:1,wholeDenominator:1,remaining:1,filteredCount:1,items:[]}
                return {ok:true,json:async()=>({snapshotId:'S',data})}
              }
              const snapshot={snapshotId:'S',profileId:'P'}
              setupFormalVerification(formal,{request,snapshot})
              setupCoverageDashboard(coverage,{request,snapshot});coverage.click()
            }""")
            dashboard = page.get_by_role("dialog", name="網羅性ダッシュボード")
            dashboard.get_by_role("button", name="完了残件").click()
            dashboard.get_by_role("button", name="残件解消・版比較").click()
            dashboard.get_by_role("button", name="関連ツールを開く").first.click()
            formal = page.get_by_role("dialog", name="ローカル形式検査 Workbench")
            expect(formal.get_by_text("網羅性で選択した検査義務を表示しました。")).to_be_visible()
            expect(formal.locator("[data-source]")).to_contain_text("F51")
            expect(formal.locator("[data-scope]")).to_have_value("C")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
