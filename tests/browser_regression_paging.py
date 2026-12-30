"""Focused browser check for bounded regression target rendering."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from functools import partial
from pathlib import Path
import argparse
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
class Quiet(SimpleHTTPRequestHandler):
    extensions_map={**SimpleHTTPRequestHandler.extensions_map,".mjs":"text/javascript"}
    def log_message(self,*args): pass

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    if args.out: args.out.mkdir(parents=True,exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,directory=str(ROOT))) as server:
        Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            try:
                page=browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.evaluate("""async()=>{
                  document.body.replaceChildren()
                  const style=document.createElement('link');style.rel='stylesheet';style.href='/viewer/styles/style.css';document.head.append(style)
                  const {setupRegressionManagement}=await import('/viewer/features/verification-plan/regression-management.mjs')
                  const button=document.createElement('button');button.textContent='開く';document.body.append(button)
                  const requiredTargets=Array.from({length:2400},(_,i)=>({testRef:'T'+i,profileId:'P',seed:i,
                    compileDigest:'C',runOptionsDigest:'O'}))
                  const attempt={...requiredTargets[0],attemptId:'A1',runId:'R1',executionStatus:'completed',
                    evidenceBinding:'incomplete',incompleteBindingFields:['seed','compileDigest']}
                  const batch={id:'B',snapshotId:'S',profileId:'P',requiredTargets,attempts:[attempt]}
                  setupRegressionManagement(button,{snapshot:{snapshotId:'S',profileId:'P'},
                    request:async()=>({ok:true,json:async()=>({snapshotId:'S',profileId:'P',status:'ok',batches:[batch]})})})
                }""")
                page.get_by_role("button",name="開く").click()
                dialog=page.get_by_role("dialog",name="Regression 管理")
                expect(dialog).to_contain_text("2400 targets")
                expect(dialog.locator("[data-rows] button")).to_have_count(102)
                dialog.locator('[data-rows] button').first.click()
                dialog.get_by_role('button',name='A1 / R1 / incomplete').click()
                expect(dialog.locator('[data-detail]')).to_contain_text('seed / compileDigest')
                if args.out:
                    dialog.get_by_text('実行対象との照合が未完了',exact=False).scroll_into_view_if_needed()
                    page.screenshot(path=str(args.out/'dark.png'))
                    page.evaluate("document.body.classList.add('light')")
                    page.screenshot(path=str(args.out/'light.png'))
                dialog.get_by_role("button",name="次の対象100件").click()
                expect(dialog).to_contain_text("101–200 / 2400")
                for _ in range(22):
                    dialog.get_by_role("button",name="次の対象100件").click()
                expect(dialog).to_contain_text("2301–2400 / 2400")
                expect(dialog.get_by_role("button",name="次の対象100件")).to_be_disabled()
                dialog.get_by_role("button",name="前の対象100件").click()
                expect(dialog).to_contain_text("2201–2300 / 2400")
            finally:
                browser.close()
                server.shutdown()

if __name__=="__main__": main()
