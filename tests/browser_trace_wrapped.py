"""Check trace invalidation inside a wrapped Markdown source row."""
from browser_pattern_sections import fixture_server, sync_playwright
from browser_compare_scroll import local_server
from pathlib import Path
import os
import sys
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            result = page.evaluate("""async () => {
              const {visibleSourceLines,sourceRangePoint,createTraceResolutionCache}=
                await import('/rendering/trace-edges.mjs')
              const pane=document.createElement('div'), row=document.createElement('div')
              Object.assign(pane.style,{position:'fixed',left:'20px',top:'30px',width:'160px',
                height:'70px',overflow:'auto',font:'14px/20px monospace'})
              Object.assign(row.style,{whiteSpace:'pre-wrap',overflowWrap:'anywhere'})
              row.className='raw';row.dataset.sourceLine='1'
              row.textContent='first anchor '+('wrapped specification text '.repeat(40))
              pane.append(row);document.body.append(pane)
              const span={startLine:1,startColumn:1,endLine:1,endColumn:6}
              const cache=createTraceResolutionCache()
              function sample(){
                const bounds=pane.getBoundingClientRect()
                const window=visibleSourceLines([row],bounds,undefined,true)
                return {window,visible:cache.get(JSON.stringify(window),
                  ()=>!!sourceRangePoint(row,span,bounds,'right'))}
              }
              try{
                const before=sample()
                pane.scrollTop=100
                return {before,after:sample()}
              }finally{pane.remove()}
            }""")
            assert result["before"]["visible"] is True, result
            assert result["after"]["visible"] is False, result
            assert result["before"]["window"]["first"] == result["after"]["window"]["first"], result
            assert result["before"]["window"]["last"] == result["after"]["window"]["last"], result
        finally:
            browser.close()
    print("Wrapped trace geometry: PASS")


def check_windowed():
    with patch.object(serve, 'EAGER_LIMIT', 0), local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1920, 'height': 1080})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            page.locator('#right-kind').select_option('rtl')
            preview = page.locator('#candidate-preview')
            if preview.is_visible() and preview.get_attribute('aria-pressed') != 'true':
                preview.click()
            page.locator('#rtl .row').first.wait_for()
            page.wait_for_function("() => document.querySelector('#spec .raw') && document.querySelector('#rtl .row')")
            if os.environ.get('SAEL_UI_EVIDENCE'):
                output = Path(os.environ['SAEL_UI_EVIDENCE'])
                output.mkdir(parents=True, exist_ok=True)
                page.locator('.link-overlay path[d]:not([d=""])').first.wait_for(state='attached')
                page.screenshot(path=str(output / 'windowed-trace-dark.png'))
                menu = page.locator('details:has(#theme)')
                menu.locator('summary').click()
                page.locator('#theme').click()
                if menu.evaluate('el => el.open'):
                    menu.locator('summary').click()
                page.screenshot(path=str(output / 'windowed-trace-light.png'))
            page.evaluate("""() => {
              const pane=document.querySelector('#spec'), bounds=pane.getBoundingClientRect();
              const row=[...pane.querySelectorAll('.raw')].find(r=>{
                const b=r.getBoundingClientRect();return b.top>=bounds.top&&b.top<bounds.bottom;
              });
              row.style.whiteSpace='pre-wrap';row.style.overflowWrap='anywhere';
              row.textContent='wrapped specification text '.repeat(150);
              pane.scrollTop+=row.getBoundingClientRect().top-bounds.top+20;
              window.traceUpdates=0;
              window.addEventListener('sael:trace-edges',()=>window.traceUpdates++);
            }""")
            page.wait_for_function('() => window.traceUpdates > 0', timeout=15000)
            before, after = page.evaluate("""async () => {
              const {visibleSourceLines}=await import('/rendering/trace-edges.mjs');
              const pane=document.querySelector('#spec');
              const sample=()=>visibleSourceLines([...pane.querySelectorAll('[data-source-line]')],
                pane.getBoundingClientRect(),undefined,true);
              const before=sample();
              window.beforeTrace=window.traceUpdates;
              pane.scrollTop+=40;
              return [before,sample()];
            }""")
            assert (before['first'], before['last']) == (after['first'], after['last']), (before, after)
            assert before.get('clips') != after.get('clips'), (before, after)
            page.wait_for_function('() => window.traceUpdates > window.beforeTrace', timeout=15000)
        finally:
            browser.close()
    print('Windowed wrapped trace scheduling: PASS')


if __name__ == "__main__":
    main()
    check_windowed()
