"""Browser interaction smoke for dependency navigation using a synthetic graph."""
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url, wait_until="domcontentloaded")
            page.evaluate("""async () => {
              const {mountChangeImpactPanel}=await import('/services/change-impact-panel.mjs')
              const host=document.createElement('div')
              host.id='synthetic-impact'
              host.style='position:fixed;inset:30px 15%;background:var(--panel);overflow:auto;z-index:9999'
              const label=document.createElement('p');label.textContent='Synthetic dependency graph'
              const marker=document.createElement('div');host.append(label,marker);document.body.append(host)
              const request=async (op,p)=>{
                if(op==='change-history')return {plans:[{id:'plan',state:'APPLIED'}]}
                if(op==='change-summary')return {state:'APPLIED',frontier:0,graphChangedPoints:2,changes:{},
                  changeCoverage:{expected:2,analyzed:2,approved:0,analysisRate:1,approvalRate:0,analysisComplete:true}}
                if(op==='change-coverage-page')return {items:[{sourceId:'source',state:'MODIFIED'}],nextOffset:null}
                if(op==='change-detail')return {change:{before:[],after:[],kinds:[]}}
                if(op==='change-page')return {items:[]}
                if(op==='change-impact-page')return {items:[{id:'end',targetRef:'end',classification:'INDIRECT_IMPACT'}]}
                if(op==='change-path')return p.targetRef==='end'
                  ?{reached:true,depth:2,root:'root',rootChange:{side:'OLD'},processed:true,alternativeCount:2,
                    alternatives:[{node:'a',edge:'ra'},{node:'b',edge:'rb'}],nextOffset:null}
                  :{reached:true,depth:1,root:'root',processed:true,alternativeCount:0,alternatives:[],nextOffset:null}
                if(op==='change-component')return {status:'COMPLETE',cyclic:true,memberCount:2,
                  members:['end','a'],nextOffset:null}
                throw Error(op)
              }
              mountChangeImpactPanel(marker,request,{openRetry:async plan=>{window.retryPlan=plan}})
            }""")
            panel = page.locator("#synthetic-impact")
            panel.locator("summary").click()
            panel.locator("[data-history]").click()
            panel.locator("[data-open]").click()
            expect(panel.locator("[data-coverage]")).to_contain_text("100.0%")
            expect(panel.locator("[data-progress]")).to_contain_text("依存変更起点 2")
            panel.locator("[data-unapproved]").click()
            expect(panel.locator("[data-coverage-list] button")).to_have_count(1)
            panel.locator("[data-coverage-list] button").click()
            panel.locator("[data-mode-impact]").click()
            panel.locator("[data-rows] button").click()
            expect(panel.locator("[data-path-status]")).to_contain_text("直前依存 2")
            expect(panel.locator("[data-path-status]")).to_contain_text("依存変更 旧版")
            panel.locator("[data-path-list] button").first.click()
            expect(panel.locator("[data-path-status]")).to_contain_text("深さ 1")
            panel.locator("[data-path-back]").click()
            expect(panel.locator("[data-path-status]")).to_contain_text("深さ 2")
            panel.locator("[data-component]").click()
            expect(panel.locator("[data-component-status]")).to_contain_text("循環あり")
            panel.locator('[data-open-retry]').click()
            assert page.evaluate('window.retryPlan') == 'plan'
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path("evidence/browser/change-retry-handoff")
                out.mkdir(parents=True, exist_ok=True)
                for theme in ("light", "dark"):
                    page.evaluate("(v)=>document.body.classList.toggle('light',v)", theme == "light")
                    panel.screenshot(path=str(out / (theme + ".png")))
            print("Change impact path browser smoke: PASS")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
