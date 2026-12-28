"""Verify local waveform display ordering and session view restoration."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit
import sys
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from browser_waveform_seek import Handler


def main():
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(ROOT / 'viewer'))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            waves = []
            def handle(route):
                query = parse_qs(urlsplit(route.request.url).query)
                meta = dict(hash='a'*64, scale='1ns', end='100', skipped='0')
                signals = [dict(id=1, name='top.clk', width=1), dict(id=2, name='top.data', width=8)]
                if 'start' in query:
                    waves.append(query)
                    route.fulfill(json=dict(state='ready', meta=meta, signals=[dict(s, initial='0', changes=[]) for s in signals],
                                            start=query['start'][0], end=query['end'][0], truncated=False))
                else:
                    route.fulfill(json=dict(state='ready', meta=meta, signals=signals, nextAfter=None, runs=[]))
            page.route('**/api/v1/waveform/**', handle)
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            page.evaluate("""async () => {
              const link=document.createElement('link');link.rel='stylesheet';link.href='/styles/style.css';document.head.append(link);
              const {setupWaveform}=await import('/features/waveform/waveform.js');
              const button=document.createElement('button');document.body.append(button);
              setupWaveform([{id:'ART-WAVE',path:'run.vcd'}],{snapshotId:'a'.repeat(64)},
                {requirement:()=>'',searchRtl:()=>{}},button);button.click();
            }""")
            panel = page.locator('.wave-panel')
            for check in panel.locator('[data-signals] input').all():
                check.check()
            expect(panel.locator('[data-save-view]')).to_be_enabled()
            panel.locator('[data-radix]').select_option('hex')
            panel.get_by_role('button', name='top.data を上へ').click()
            expect(panel.locator('[data-chosen] > div').first).to_contain_text('top.data')
            panel.locator('[data-save-view]').click()
            count = len(waves)
            output = ROOT / 'evidence/browser/wave-display-order'
            output.mkdir(parents=True, exist_ok=True)
            for theme in ('dark', 'light'):
                page.evaluate('(light) => document.body.classList.toggle("light", light)', theme == 'light')
                page.screenshot(path=str(output / (theme + '.png')))
            panel.get_by_role('button', name='top.data を下へ').click()
            panel.locator('[data-radix]').select_option('binary')
            assert len(waves) == count
            panel.locator('[data-restore-view]').click()
            expect(panel.locator('[data-chosen] > div').first).to_contain_text('top.data')
            expect(panel.locator('[data-radix]')).to_have_value('hex')
        finally:
            browser.close()
            server.shutdown()
    print('Wave display order: PASS')


if __name__ == '__main__':
    main()
