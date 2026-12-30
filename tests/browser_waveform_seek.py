"""Check waveform navigation across a truncated display window."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit
import mimetypes
import os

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
            seeks = []
            def route_wave(route):
                query = parse_qs(urlsplit(route.request.url).query)
                meta = dict(hash='a' * 64, scale='1ns', end='100', skipped='0')
                signal = dict(id=1, name='top.clk', width=1)
                if 'seekTick' in query:
                    seeks.append(query)
                    tick = '80' if query['direction'][0] == 'next' else '5'
                    route.fulfill(json=dict(state='ready', tick=tick))
                elif 'start' in query:
                    start, end = query['start'][0], query['end'][0]
                    lanes = [dict(id=int(s), name='top.clk' if s == '1' else 'top.data', width=1,
                                  initial='0', changes=[[start, '1']], validBefore=None)
                             for s in query['signals'][0].split(',')]
                    route.fulfill(json=dict(state='ready', meta=meta, signals=lanes,
                                            start=start, end=end, truncated=start == '0'))
                else:
                    route.fulfill(json=dict(state='ready', meta=meta, signals=[dict(**signal, type='wire'),
                                            dict(id=2, name='top.data', width=1, type='wire')],
                                            nextOffset=None, runs=[dict(runId='RUN-1', profileId='P')]))
            page.route('**/api/v1/waveform/**', route_wave)
            page.evaluate("""async () => {
              const {setupWaveform}=await import('/features/waveform/waveform.js');
              const button=document.createElement('button');document.body.append(button);
              setupWaveform([{id:'ART-WAVE',path:'run.vcd'}],{snapshotId:'a'.repeat(64)},
                {requirement:()=>'',searchRtl:()=>{}},button);button.click();
            }""")
            panel = page.locator('.wave-panel')
            panel.locator('[data-signals] input').first.check()
            expect(panel.locator('[data-status]')).to_contain_text('上限')
            panel.get_by_role('button', name='次の変化').click()
            expect(panel.locator('[data-tick]')).to_have_value('80')
            expect(panel.locator('[data-start]')).to_have_value('80')
            panel.get_by_role('button', name='前の変化').click()
            expect(panel.locator('[data-tick]')).to_have_value('5')
            expect(panel.locator('[data-start]')).to_have_value('5')
            panel.locator('[data-signals] input').nth(1).check()
            expect(panel.locator('[data-cursor-signal] option')).to_have_count(3)
            panel.locator('[data-cursor-signal]').select_option('2')
            panel.get_by_role('button', name='次の変化').click()
            expect(panel.locator('[data-tick]')).to_have_value('80')
            assert seeks[-1]['signals'] == ['2']
            expect(panel.locator('[data-wave-lane]')).not_to_have_attribute('hidden', '')
            panel.locator('[data-end]').fill('95')
            panel.locator('[data-window]').get_by_role('button', name='表示', exact=True).click()
            expect(panel.locator('[data-tick]')).to_have_value('80')
            expect(panel.locator('[data-cursor-signal]')).to_have_value('2')
            canvas = panel.locator('canvas')
            canvas.click(position={'x': 20, 'y': 40})
            expect(panel.locator('[data-cursor-signal]')).to_have_value('1')
            panel.locator('[data-cursor-signal]').select_option('')
            expect(panel.locator('[data-wave-lane]')).to_be_hidden()
            # Supply dense, ordered transitions and exercise the canvas aggregation path.
            def dense_wave(route):
                meta = dict(hash='a' * 64, scale='1ns', end='10000', skipped='0')
                signal = dict(id=1, name='top.clk', width=1, initial='0',
                              changes=[[str(t), str(t % 2)] for t in range(1, 5001)])
                route.fulfill(json=dict(state='ready', meta=meta, signals=[signal],
                                        start='0', end='10000', truncated=False))
            page.route('**/api/v1/waveform/**', dense_wave)
            panel.locator('[data-start]').fill('0')
            panel.locator('[data-end]').fill('10000')
            with page.expect_response(lambda r: '/api/v1/waveform/' in r.url and 'end=10000' in r.url):
                panel.locator('[data-window]').get_by_role('button', name='表示', exact=True).click()
            expect(panel.locator('[data-status]')).to_contain_text('1ns')
            page.wait_for_function("""() => {
              const c=document.querySelector('.wave-panel canvas')
              const p=c.getContext('2d').getImageData(190,31,100,24).data
              for(let i=0;i<p.length;i+=4) if(p[i+1]>150&&p[i+1]>p[i]*1.3)return true
              return false
            }""")
            def wide_wave(route):
                meta = dict(hash='a' * 64, scale='1ns', end='10000', skipped='0')
                signal = dict(id=1, name='top.bus', width=512, initial='x' * 512, changes=[])
                route.fulfill(json=dict(state='ready', meta=meta, signals=[signal],
                                        start='0', end='10000', truncated=False))
            page.route('**/api/v1/waveform/**', wide_wave)
            with page.expect_response(lambda r: '/api/v1/waveform/' in r.url):
                panel.locator('[data-window]').get_by_role('button', name='表示', exact=True).click()
            panel.locator('[data-tick]').fill('10')
            panel.locator('[data-tick]').press('Enter')
            expect(panel.locator('[data-cursor]')).to_contain_text('省略')
            panel.locator('[data-value-inspector] summary').click()
            expect(panel.locator('[data-value-label]')).to_contain_text('512 bit')
            expect(panel.locator('[data-value-full]')).to_have_text('x' * 512)
            if output := os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(output)
                directory.mkdir(parents=True, exist_ok=True)
                page.add_style_tag(url='/styles/style.css')
                page.screenshot(path=str(directory / 'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory / 'light.png'))
            panel.evaluate('el => el.close()')
            page.evaluate("""async () => {
              const {setupWaveform}=await import('/features/waveform/waveform.js')
              const button=document.createElement('button');document.body.append(button)
              window.lastSourceJump=null
              window.addEventListener('sael:source-jump',e=>window.lastSourceJump=e.detail,{once:true})
              const view=setupWaveform([{id:'VCD',path:'run.vcd'},{id:'RTL',path:'fifo.sv',hash:'rtl-hash'}],
                {snapshotId:'a'.repeat(64)},{requirement:()=>'',searchRtl:()=>{}},button)
              window.failureView=view
              view.openSignal({artifactId:'VCD',signalId:1,name:'top.clk',
                sourceCandidate:{artifact:'RTL',hash:'rtl-hash',word:'clk',
                  span:{startLine:4,startColumn:2,endLine:4,endColumn:5}}})
            }""")
            active = page.locator('.wave-panel[open]')
            expect(active.locator('[data-source-candidate-label]')).to_contain_text('対応未確認')
            if output:
                page.locator('body').evaluate("body => body.classList.remove('light')")
                active.locator('[data-source-candidate]').screenshot(path=str(directory / 'candidate-dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                active.locator('[data-source-candidate]').screenshot(path=str(directory / 'candidate-light.png'))
            active.locator('[data-source-candidate-open]').click()
            assert page.evaluate('window.lastSourceJump.artifact') == 'RTL'
            assert page.evaluate('window.lastSourceJump.span.startLine') == 4
            page.unroute('**/api/v1/waveform/**')
            page.route('**/api/v1/waveform/**', route_wave)
            page.evaluate("""() => window.failureView.openFailure('VCD',{
              runId:'RUN-2',profileId:'P',tick:50,returnToFailure:()=>true})""")
            active = page.locator('.wave-panel[open]')
            expect(active.locator('[data-status]')).to_contain_text('対応を確認できません')
            page.evaluate("""() => window.failureView.openFailure('VCD',{
              runId:'RUN-1',profileId:'P',tick:50,range:{runId:'RUN-1',start:45,end:55},
              returnToFailure:()=>{window.returnedToFailure=true;return true}})""")
            expect(active.locator('[data-status]')).to_contain_text('timebase')
            active.locator('[data-confirm-failure-tick]').click()
            active.locator('[data-signals] input').first.check()
            expect(active.locator('[data-tick]')).to_have_value('50')
            expect(active.locator('[data-start]')).to_have_value('45')
            if output:
                for theme in ('dark', 'light'):
                    page.evaluate("(theme) => document.body.classList.toggle('light', theme === 'light')", theme)
                    page.screenshot(path=str(directory / ('failure-wave-' + theme + '.png')))
            active.get_by_role('button', name='元の FAIL へ戻る').click()
            assert page.evaluate('window.returnedToFailure')
        finally:
            browser.close()
            server.shutdown()


if __name__ == '__main__':
    main()
