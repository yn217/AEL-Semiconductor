"""Focused browser check of old/new comparison using synthetic run records."""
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
              const {setupFailureAnalysis}=await import('/features/contracts/failure-analysis.mjs')
              const button=document.createElement('button');document.body.append(button)
              setupFailureAnalysis(button,{snapshot:{snapshotId:'a'.repeat(64)},profileId:'p',
                request:async url=>({ok:true,json:async()=>{
                  if(url.includes('/regression-management')){
                    const target={testRef:'T',profileId:'p',seed:1,compileDigest:'c',runOptionsDigest:'r'}
                    return {status:'ok',snapshotId:'a'.repeat(64),profileId:'p',batches:[{id:'B',
                      requiredTargets:[target],attempts:[{...target,runId:'old',attemptId:'A',
                        snapshotId:'a'.repeat(64),requiredCheckpointIds:['PAT/CP']}]}]}
                  }
                  const q=new URL(url,location.href).searchParams
                  if(q.has('group'))return q.get('group')==='all'
                    ?{total:1,items:[{signature:'a'.repeat(64),reason:'timeout',count:25}]}
                    :{total:25,indices:Array.from({length:Math.min(20,25-Number(q.get('start')))},(_,i)=>i+Number(q.get('start')))}
                  return {total:2,allCount:2,failureGroups:q.has('filter')?{total:1,items:[]}:null,items:[
                  {recordId:'R1',runId:'old',status:'fail',freshness:'stale',provenance:'imported',
                   manifest:{inputs:{rtl:'a'},tool:'sim',seed:1,profileId:'p'}},
                  {recordId:'R2',runId:'new',status:'pass',freshness:'current',provenance:'imported',
                   commandCheck:'matched',resultAudit:{status:'SUSPECT',reasons:['contradictory_run_verdicts']},
                   manifest:{inputs:{rtl:'b'},tool:'sim',seed:1,profileId:'p'}}]}
                }})})
              button.click()
            }""")
            dialog = page.locator("#failure-analysis-view")
            dialog.locator("details").first.locator("summary").click()
            dialog.locator("[data-pattern]").fill("PAT")
            dialog.locator("[data-checkpoint]").fill("CP")
            dialog.locator("[data-recorded-all]").click()
            audit = dialog.get_by_text("PASS 証跡に要確認事項", exact=True).first
            audit.click()
            expect(dialog.get_by_text("同じ Run・チェックポイントに PASS と FAIL が記録されています。")).to_be_visible()
            boxes = dialog.locator("[data-run-choice]")
            boxes.nth(0).check()
            boxes.nth(1).check()
            expect(dialog.locator("[data-run-compare]")).to_contain_text("旧原因の修正は未確定")
            dialog.locator("[data-compare-swap]").click()
            dialog.locator("[data-recorded-form] button").first.click()
            dialog.get_by_role("button", name="登録済み再検証対象を照合").click()
            expect(dialog.get_by_role("button", name="再検証対象を引継ぎ出力")).to_be_visible()
            group = dialog.locator("[data-recorded-groups] details").first
            group.locator("summary").click()
            expect(group.locator("button").first).to_contain_text("FAIL #1")
            group.get_by_role("button", name="次へ").click()
            expect(group.locator("button").first).to_contain_text("FAIL #21")
            expect(dialog.locator("[data-run-compare]")).to_contain_text("解消は未確認")
            dialog.locator("[data-compare-swap]").click()
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path("evidence/browser/checkpoint-verdict-conflict")
                out.mkdir(parents=True, exist_ok=True)
                for theme in ("light", "dark"):
                    page.evaluate("(v)=>document.body.classList.toggle('light',v)", theme == "light")
                    dialog.locator("details").first.screenshot(path=str(out / (theme + ".png")))
            print("Failure run comparison browser smoke: PASS")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
