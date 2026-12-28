"""Check mounted-row reuse while scrolling two large synthetic source panes."""
import argparse
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright
from browser_coverage_matrix_scale import Handler, ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(ROOT))) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    for theme in ('light', 'dark'):
                        page = browser.new_page(viewport={'width': 1440, 'height': 900}, color_scheme=theme)
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.set_content('<header><button id="sync">アンカー同期スクロール</button></header>'
                                         '<main><section><h3>仕様</h3><div class="pane" id="spec"></div></section>'
                                         '<section><h3>RTL</h3><div class="pane" id="rtl"></div></section></main>')
                        page.add_style_tag(url=f'http://127.0.0.1:{server.server_port}/viewer/styles/style.css')
                        page.add_style_tag(content='main{display:flex;gap:16px}section{flex:1;min-width:0}'
                                           '.pane{height:65vh;overflow:auto;font:14px/20px monospace;'
                                           'background:var(--panel);color:var(--text)}.source-row{height:20px;white-space:pre}')
                        if theme == 'light':
                            page.evaluate("document.documentElement.classList.add('light')")
                        page.evaluate("""async () => {
                          const {setupAnchorScrollSync}=await import('/viewer/rendering/anchor-scroll-sync.mjs')
                          const panes=['spec','rtl'].map(id=>document.getElementById(id))
                          let queries=0
                          for(const [index,pane] of panes.entries()){
                            const artifact=index?'RTL':'SPEC', fragment=document.createDocumentFragment()
                            for(let i=1;i<=10000;i++){
                              const row=document.createElement('div');row.className='source-row'
                              row.dataset.sourceLine=i;row.dataset.sourceArtifact=artifact
                              row.textContent=String(i).padStart(5)+'  '+(index?'assign signal_'+i+' = value;':'仕様行 '+i)
                              fragment.append(row)
                            }
                            pane.append(fragment)
                            const query=pane.querySelector.bind(pane)
                            pane.querySelector=selector=>{queries++;return query(selector)}
                            pane.scrollTop=9950*20
                          }
                          const sync=setupAnchorScrollSync(document.querySelector('#sync'),panes)
                          const anchor=artifact=>({valid:true,artifact,snapshot:{span:{startLine:9970}}})
                          sync.setPair(anchor('SPEC'),anchor('RTL'))
                          window.fixture={panes,sync,get queries(){return queries}}
                        }""")
                        page.locator('#sync').click()
                        result = page.evaluate("""async () => {
                          const frame=()=>new Promise(r=>requestAnimationFrame(r))
                          await frame();await frame()
                          const f=window.fixture, initial=f.queries
                          for(let i=0;i<40;i++){f.panes[0].scrollTop+=1;await frame();await frame()}
                          const after=f.queries
                          const old=f.panes[0].querySelector('[data-source-line="9970"]')
                          old.replaceWith(old.cloneNode(true))
                          f.panes[0].scrollTop+=1;await frame();await frame()
                          return {initial,after,replaced:f.queries}
                        }""")
                        # The test's explicit query also increments the instrumented counter.
                        assert result['initial'] == 2 and result['after'] == 2, result
                        assert result['replaced'] == 4, result
                        if args.evidence:
                            args.evidence.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(args.evidence / f'{theme}.png'))
                        print(theme, result)
                        page.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
