"""Check waveform navigation across a truncated display window."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit
import mimetypes

from playwright.sync_api import expect, sync_playwright


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**mimetypes.types_map, '.mjs': 'text/javascript', '.js': 'text/javascript'}

    def do_GET(self):
        if self.path == '/':
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            self.wfile.write(b'<!doctype html><html><body></body></html>')
        else:
            super().do_GET()


def main():
    viewer = Path(__file__).resolve().parents[1] / 'viewer'
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(viewer))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page()
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            def route_wave(route):
                query = parse_qs(urlsplit(route.request.url).query)
                meta = dict(hash='a' * 64, scale='1ns', end='100', skipped='0')
                signal = dict(id=1, name='top.clk', width=1)
                if 'seekTick' in query:
                    tick = '80' if query['direction'][0] == 'next' else '5'
                    route.fulfill(json=dict(state='ready', tick=tick))
                elif 'start' in query:
                    start, end = query['start'][0], query['end'][0]
                    lane = dict(**signal, initial='0', changes=[[start, '1']], validBefore=None)
                    route.fulfill(json=dict(state='ready', meta=meta, signals=[lane],
                                            start=start, end=end, truncated=start == '0'))
                else:
                    route.fulfill(json=dict(state='ready', meta=meta, signals=[dict(**signal, type='wire')],
                                            nextOffset=None, runs=[]))
            page.route('**/api/v1/waveform/**', route_wave)
            page.evaluate("""async () => {
              const {setupWaveform}=await import('/waveform.js');
              const button=document.createElement('button');document.body.append(button);
              setupWaveform([{id:'ART-WAVE',path:'run.vcd'}],{snapshotId:'a'.repeat(64)},
                {requirement:()=>'',searchRtl:()=>{}},button);button.click();
            }""")
            panel = page.locator('.wave-panel')
            panel.locator('[data-signals] input').check()
            expect(panel.locator('[data-status]')).to_contain_text('上限')
            panel.get_by_role('button', name='次の変化').click()
            expect(panel.locator('[data-tick]')).to_have_value('80')
            expect(panel.locator('[data-start]')).to_have_value('80')
            panel.get_by_role('button', name='前の変化').click()
            expect(panel.locator('[data-tick]')).to_have_value('5')
            expect(panel.locator('[data-start]')).to_have_value('5')
        finally:
            browser.close()
            server.shutdown()


if __name__ == '__main__':
    main()
