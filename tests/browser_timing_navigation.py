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
            page.evaluate("""async () => {
              document.body.replaceChildren();
              const button=document.createElement('button');document.body.append(button);
              const {setupTimingChart}=await import('/timing-view.js');
              setupTimingChart({},button);button.click();
            }""")
            panel = page.get_by_role('dialog', name='Timing Chart 読み取り')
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
        finally:
            browser.close()
            server.shutdown()


if __name__ == '__main__':
    main()
