"""Verify source search and diff can reach files beyond the first page."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from browser_timing_navigation import TestHandler


def main():
    root = Path(__file__).resolve().parents[1]
    handler = partial(TestHandler, directory=str(root / 'viewer'))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page()
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            page.evaluate("""async () => {
              document.body.innerHTML='<button id="diff-open"></button><div id="spec"></div><div id="rtl"></div><div id="verification"></div>';
              const files=Array.from({length:205},(_,i)=>({kind:'Artifact',artifactKind:'rtl',
                id:'R'+i,path:'rtl/'+i+'.sv',hash:'a'.repeat(64)}));
              const {setupSourceSearch}=await import('/features/spec-rtl/source-search.js');
              const search=setupSourceSearch(()=>null,()=>files);
              const {setupSourceDiff}=await import('/features/spec-rtl/source-diff.js');
              const worker=new EventTarget();
              worker.postMessage=m=>{
                if(m.type==='file-search')queueMicrotask(()=>worker.dispatchEvent(new MessageEvent('message',{
                  data:{type:'file-search',side:m.side,ticket:m.ticket,offset:m.offset,
                    total:files.length,ids:files.slice(m.offset,m.offset+100).map(f=>f.id)}
                })));
              };
              setupSourceDiff({records:files,snapshotId:'test'},worker);
              search.open('rtl','test');
            }""")
            search = page.locator('#source-search')
            search.locator('[data-file-next]').click()
            expect(search.locator('[data-file-count]')).to_contain_text('101')
            search.locator('[data-file-select]').select_option('R150')
            page.keyboard.press('Escape')
            page.evaluate("document.querySelector('#source-diff-dialog').showModal()")
            diff = page.locator('#source-diff-dialog')
            diff.locator('[data-file-next]').click()
            expect(diff.locator('[data-file-count]')).to_contain_text('101')
            diff.locator('[data-file]').select_option('R150')
            diff.locator('[data-file-prev]').click()
            expect(diff.locator('[data-file-count]')).to_contain_text('1–100')
        finally:
            browser.close()
            server.shutdown()


if __name__ == '__main__':
    main()
