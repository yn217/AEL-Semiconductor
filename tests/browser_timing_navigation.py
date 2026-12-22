"""Exercise timing cursor navigation in the bundled browser UI."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import json
import mimetypes

from playwright.sync_api import expect, sync_playwright


class TestHandler(SimpleHTTPRequestHandler):
    extensions_map = {**mimetypes.types_map, '.mjs': 'text/javascript', '.js': 'text/javascript'}

    def do_GET(self):
        if self.path == '/':
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(b'<!doctype html><html><body></body></html>')
        else:
            super().do_GET()


def main():
    root = Path(__file__).resolve().parents[1]
    handler = partial(TestHandler, directory=str(root / 'viewer'))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page()
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            page.route('**/api/v1/source-preview?*', lambda route: route.fulfill(
                json={'rows': ['仕様の前文', '空時は読出し禁止', '次の節'], 'truncated': []}))
            page.route('**/api/v1/source-search?*', lambda route: route.fulfill(
                json={'items': [{'line': 2, 'column': 8, 'preview': 'assign rd = 1;'}], 'next': None}))
            page.route('**/api/v1/source-columns?*', lambda route: route.fulfill(
                json={'text': 'assign rd = 1;', 'next': None}))
            page.evaluate("""async () => {
              document.body.replaceChildren();
              const button=document.createElement('button');document.body.append(button);
              const {setupTimingChart}=await import('/features/waveform/timing-view.js');
              setupTimingChart({files:[{id:'SPEC',hash:'a'.repeat(64)},
                {id:'RTL',artifactKind:'rtl',path:'rtl/fifo.sv',hash:'b'.repeat(64)}],session:'test',
                requirementContext:()=>({id:'REQ-1',title:'Empty',anchor:{artifact:'SPEC',
                  snapshot:{span:{startLine:2,startColumn:4,endLine:2,endColumn:9}}}}),
                jumpToSource:(anchor,id)=>{document.body.dataset.jumped=id},
                jumpToRtl:(file,span)=>{document.body.dataset.rtlJump=file.id+':'+span.startColumn}},button);button.click();
            }""")
            panel = page.get_by_role('dialog', name='Timing Chart 読み取り')
            expect(panel.locator('.timing-spec-preview mark')).to_have_text('読出し禁止')
            chart = {'formatVersion': 2, 'timeline': {'end': 12}, 'signals': [
                {'id': 'rd', 'type': 'binary', 'values': [
                    {'start': 0, 'value': 0}, {'start': 4, 'value': 1}, {'start': 8, 'value': 0}]}]}
            panel.locator('[data-file]').set_input_files({
                'name': 'fifo.tcd', 'mimeType': 'application/json', 'buffer': json.dumps(chart).encode()})
            panel.get_by_role('button', name='rd · binary').click()
            next_change = panel.get_by_role('button', name='次の変化')
            previous = panel.get_by_role('button', name='前の変化')
            cursor = panel.locator('[data-cursor]')
            next_change.click()
            expect(cursor).to_have_value('0')
            next_change.click()
            expect(cursor).to_have_value('4')
            expect(panel.locator('[data-values]')).to_contain_text('rd=1')
            panel.locator('[data-marker-name]').fill('read accepted')
            panel.locator('[data-add-marker]').click()
            expect(panel.locator('[data-markers]')).to_contain_text('read accepted · 4')
            expect(panel.locator('[data-markers]')).to_contain_text('rd=1')
            previous.click()
            expect(cursor).to_have_value('0')
            expect(previous).to_be_disabled()
            panel.get_by_role('button', name='read accepted · 4').click()
            expect(cursor).to_have_value('4')
            expect(panel.locator('[data-values]')).to_contain_text('rd=1')
            panel.locator('[data-markers]').get_by_role('button', name='削除').click()
            expect(panel.locator('[data-markers] button')).to_have_count(0)
            panel.get_by_role('button', name='RTL照合 · rd').click()
            panel.locator('[data-rtl-file]').select_option('RTL')
            panel.locator('[data-rtl-search]').click()
            panel.locator('[data-rtl-results] button').first.click()
            expect(panel.locator('[data-rtl-preview] mark')).to_have_text('rd')
            panel.locator('[data-rtl-open]').click()
            expect(page.locator('body')).to_have_attribute('data-rtl-jump', 'RTL:8')
            page.locator('body > button').first.click()
            panel.get_by_role('button', name='選択中の仕様原文へ').click()
            expect(page.locator('body')).to_have_attribute('data-jumped', 'REQ-1')
        finally:
            browser.close()
            server.shutdown()


if __name__ == '__main__':
    main()
