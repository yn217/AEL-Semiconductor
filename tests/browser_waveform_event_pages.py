"""Check the bounded waveform event table and signal navigation."""
from urllib.parse import parse_qs, urlsplit
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded")
            meta = dict(hash='a' * 64, scale='1ns', end='100', skipped='0')
            signals = [dict(id=i, name=f'top.s{i}', width=1, type='wire') for i in range(1, 18)]

            def respond(route):
                query = parse_qs(urlsplit(route.request.url).query)
                if 'start' in query:
                    ids = set(map(int, query['signals'][0].split(',')))
                    lanes = [dict(**s, initial='0', changes=[['5', '1']], validBefore=None)
                             for s in signals if s['id'] in ids]
                    route.fulfill(json=dict(state='ready', meta=meta, signals=lanes,
                        start=query['start'][0], end=query['end'][0], truncated=False))
                else:
                    route.fulfill(json=dict(state='ready', meta=meta, signals=signals, nextAfter=None, runs=[]))

            page.route('**/api/v1/waveform/**', respond)
            page.evaluate("""async () => {
              const {setupWaveform}=await import('/features/waveform/waveform.js')
              const b=document.createElement('button');document.body.append(b)
              setupWaveform([{id:'W',path:'run.vcd'}],{snapshotId:'a'.repeat(64)},
                {requirement:()=>'',searchRtl:()=>{}},b);b.click()
            }""")
            panel = page.locator('.wave-panel')
            panel.locator('[data-signals] input').first.wait_for(state='attached')
            panel.locator('[data-signals] input').evaluate_all('(items)=>items.forEach(x=>x.click())')
            expect(panel.locator('[data-cursor-signal] option')).to_have_count(18)
            panel.locator('[data-tick]').fill('5')
            panel.locator('[data-tick]').press('Enter')
            panel.locator('[data-tick-events] summary').click()
            panel.get_by_role('button', name='次の信号').last.click()
            expect(panel.locator('[data-event-rows]')).to_contain_text('top.s17')
            expect(panel.locator('[data-event-rows] table tr')).to_have_count(2)
        finally:
            browser.close()


if __name__ == '__main__':
    main()
