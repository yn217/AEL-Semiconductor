"""Focused browser check of evidence paging with an explicitly synthetic review."""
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
              const {createImpactEvidenceReview}=await import('/features/spec-rtl/impact-evidence-review.mjs')
              const panel=createImpactEvidenceReview({snapshot:'new',baseline:'old',runId:'RUN',
                request:async url=>{
                  const q=new URL(url,location.href).searchParams
                  const data=q.has('binding')
                    ? {bindingDigest:'a'.repeat(64),total:75,nextOffset:q.get('offset')==='0'?50:null,
                       items:q.get('offset')==='0'?[['R0',{}]]:[['R50',{}]]}
                    : {bindingDigest:'a'.repeat(64),applicability:'REUSE_CANDIDATE',binding:{scope:{},dependencySet:{}}}
                  return {ok:true,json:async()=>({data})}
                }})
              const host=document.createElement('div')
              host.id='synthetic-review-test'
              host.style='position:fixed;inset:40px 20% 40px;background:var(--panel);overflow:auto;z-index:9999'
              const label=document.createElement('p');label.textContent='Synthetic review fixture'
              host.append(label,panel);document.body.append(host)
            }""")
            panel = page.locator("#synthetic-review-test")
            panel.locator("[data-pages] summary").click()
            expect(panel.locator("[data-page-status]")).to_contain_text("75")
            panel.locator("[data-next]").click()
            expect(panel.locator("[data-page-output]")).to_contain_text("R50")
            expect(panel.locator("[data-next]")).to_be_disabled()
            panel.locator("[data-section]").select_option("artifacts")
            expect(panel.locator("[data-page-output]")).to_contain_text("R0")
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path("evidence/browser/impact-evidence-pages")
                out.mkdir(parents=True, exist_ok=True)
                for theme in ("light", "dark"):
                    page.evaluate("(theme) => document.body.classList.toggle('light', theme==='light')", theme)
                    panel.screenshot(path=str(out / (theme + ".png")))
            print("Impact evidence paging browser smoke: PASS")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
