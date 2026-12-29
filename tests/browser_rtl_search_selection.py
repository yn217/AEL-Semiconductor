"""Verify signal search uses an explicitly selected RTL artifact."""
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
            requests = []
            def search(route):
                requests.append(route.request.url)
                route.fulfill(json={'items': [], 'next': None})
            page.route('**/api/v1/source-search?*', search)
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            page.evaluate("""async () => {
              document.body.innerHTML='<div id="spec"></div><div id="rtl"></div><div id="verification"></div>';
              const {setupSourceSearch}=await import('/features/spec-rtl/source-search.js');
              const files=[{id:'S',artifactKind:'spec',path:'spec.md'},
                {id:'A',artifactKind:'rtl',path:'a.sv',hash:'a'.repeat(64)},
                {id:'B',artifactKind:'rtl',path:'b.sv',hash:'b'.repeat(64)}];
              const search=setupSourceSearch(()=>null,()=>files);
              search.setSession('test','snapshot');search.open('rtl','rd_accept');
            }""")
            dialog = page.get_by_role('dialog', name='原文を検索')
            expect(dialog.get_by_role('status')).to_contain_text('選択してください')
            assert not requests
            dialog.locator('[data-file-select]').select_option('B')
            dialog.get_by_role('button', name='検索', exact=True).click()
            expect(dialog.get_by_role('status')).to_contain_text('b.sv')
            assert len(requests) == 1 and 'artifact=B' in requests[0]
            page.keyboard.press('Escape')
            page.route('**/api/v1/global-source-search?*', lambda route: route.fulfill(json={
                'file': {'id': 'B', 'path': 'b.sv', 'hash': 'b' * 64, 'artifactKind': 'rtl'},
                'items': [{'line': 12, 'column': 4, 'preview': 'rd_accept'}],
                'next': None, 'index': 1, 'total': 3}))
            page.evaluate("""() => window.addEventListener('sael:source-trace',
              event => { window.traceDetail=event.detail })""")
            page.keyboard.press('Control+Shift+F')
            global_dialog = page.get_by_role('dialog', name='全体原文検索')
            global_dialog.get_by_role('searchbox').fill('rd_accept')
            global_dialog.get_by_role('button', name='検索', exact=True).click()
            global_dialog.get_by_role('button', name='一致範囲の関連要求').click()
            assert page.evaluate('window.traceDetail') == {
                'artifact': 'B', 'hash': 'b' * 64, 'line': 12, 'column': 4, 'endColumn': 13}
        finally:
            browser.close()
            server.shutdown()


if __name__ == '__main__':
    main()
