"""Exercise sparse coverage matrices using the real dashboard and a synthetic response."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]

class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.mjs': 'text/javascript'}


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
                        page.goto(f'http://127.0.0.1:{server.server_port}/', wait_until='commit')
                        page.set_content('<button id="open">網羅性</button>')
                        page.add_style_tag(url=f'http://127.0.0.1:{server.server_port}/viewer/styles/style.css')
                        if theme == 'light':
                            page.evaluate("document.documentElement.classList.add('light')")
                        page.evaluate("""async () => {
                          const {setupCoverageDashboard}=await import('/viewer/services/coverage-dashboard.mjs')
                          const items=Array.from({length:50},(_,i)=>({document:'DOC-'+i,group:'GROUP-'+i,
                            numerator:1,denominator:2,approved:0,excluded:0}))
                          items.push({document:'DOC-1',group:'GROUP-0',numerator:1,denominator:2,approved:0,excluded:0})
                          const request=async url=>({ok:true,json:async()=>({snapshotId:'snapshot',data:
                            url.includes('mode=matrix')?{items,fresh:true}: {scopes:[{scopeId:'scope'}],snapshot:'snapshot',profile:'profile',
                              generation:1,cards:[{family:'A',name:'Test',snapshots:[{snapshotId:'sid',axis:'x'}]}]}})})
                          setupCoverageDashboard(document.querySelector('#open'),{request,snapshot:{snapshotId:'snapshot'}})
                        }""")
                        page.locator('#open').click()
                        page.get_by_role('button', name='行列').first.click()
                        table = page.locator('[data-content] table')
                        table.wait_for()
                        count = table.locator('td').count()
                        assert count <= 150, count
                        first = table.get_by_role('button', name='1/2').first
                        first.focus()
                        first.press('ArrowDown')
                        assert page.evaluate('document.activeElement.getAttribute("aria-label")').startswith('DOC-1 GROUP-0 ')
                        assert table.locator('tbody tr').first.evaluate("e => [...e.cells].reduce((n,c)=>n+c.colSpan,0)") == 51
                        if args.evidence:
                            args.evidence.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(args.evidence / f'{theme}.png'))
                        page.get_by_role('button', name='グループを行に表示').click()
                        assert table.locator('tbody tr').count() == 50
                        page.locator('[data-content] input').fill('GROUP-0')
                        assert table.locator('tbody tr').count() == 1
                        print(theme, 'rendered cells:', count)
                        page.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
