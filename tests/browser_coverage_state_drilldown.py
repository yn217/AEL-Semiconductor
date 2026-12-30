"""Focused browser check for coverage state drilldown."""
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.mjs': 'text/javascript'}


def main():
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(ROOT))) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    for theme in ('light', 'dark'):
                        page = browser.new_page(color_scheme=theme)
                        page.goto(f'http://127.0.0.1:{server.server_port}/', wait_until='commit')
                        page.set_content('<button id="open">網羅性</button>')
                        page.add_style_tag(url='/viewer/styles/style.css')
                        if theme == 'light':
                            page.evaluate("document.body.classList.add('light')")
                        page.evaluate("""async () => {
                          const {setupCoverageDashboard}=await import('/viewer/services/coverage-dashboard.mjs')
                          window.queries=[]
                          const request=async url=>{
                            const q=new URL(url,location.href).searchParams;queries.push(Object.fromEntries(q))
                            const data=!q.has('scope')?{scopes:[{scopeId:'scope'}]}:q.get('mode')==='page'?{axis:'PROCESSED',state:'FIXED',denominator:4,
                              remaining:2,filteredCount:1,fresh:true,stateCounts:{execution:{FAIL:1,PASS:3}},
                              items:[{id:'M1',states:{execution:'FAIL'},refs:[]}]}:
                              {scopeId:'scope',snapshot:'snapshot',profile:'profile',generation:1,
                               cards:[{family:'COV-004',name:'test',snapshots:[{snapshotId:'sid',axis:'PROCESSED'}]}]}
                            return {ok:true,json:async()=>({snapshotId:'snapshot',data})}
                          }
                          setupCoverageDashboard(document.querySelector('#open'),{request,snapshot:{snapshotId:'snapshot'}})
                        }""")
                        page.locator('#open').click()
                        page.get_by_role('button', name='詳細', exact=True).first.click(timeout=5000)
                        page.get_by_role('button', name='FAIL 1', exact=True).click()
                        expect(page.get_by_label('義務の表示条件')).to_have_value('dimension')
                        assert page.evaluate("queries.at(-1).dimension==='execution' && queries.at(-1).value==='FAIL'")
                        evidence = os.environ.get('SAEL_DASHBOARD_EVIDENCE')
                        if evidence:
                            path = Path(evidence)
                            path.mkdir(parents=True, exist_ok=True)
                            page.locator('dialog').screenshot(path=str(path / (theme + '.png')))
                        page.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
