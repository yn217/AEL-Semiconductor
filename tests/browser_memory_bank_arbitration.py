"""Capture the actual memory comparison panel with a scoped bank policy."""
import argparse
from pathlib import Path
import sys
from threading import Thread
from http.server import ThreadingHTTPServer

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = ROOT / 'examples/sync_fifo'
        server.state = serve.State(server)
        model = server.state.refresh()
        model.memory_contract_cases = [dict(profile=model.profile, memory=dict(depth=16, width=8, bankCount=2,
            addressMapping='low_interleave', sourceAnchors=['MEM-SPEC'], ports=[
                dict(id='W', kind='w', domainRef='CLK'), dict(id='R', kind='r', domainRef='CLK')]),
            pre={2: 18, 4: 86}, accesses=[dict(port='W', op='write', address=2, data=52),
                                        dict(port='R', op='read', address=4)],
            bankPolicy=dict(snapshotId=model.snapshot_id, profileId=model.profile, capacityPerBank=1,
                            priority=['R', 'W'], sourceAnchors=['BANK-SPEC']))]
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    for theme in ('dark', 'light'):
                        page = browser.new_page(viewport=dict(width=1600, height=1000))
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('#spec .raw').first.wait_for(state='attached', timeout=60000)
                        if theme == 'light':
                            page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open = true')
                            page.locator('#theme').click()
                        page.locator('#aux-toggle').evaluate('e => e.click()')
                        page.locator('#topology > details > summary').click()
                        page.locator('#topology [data-explore-module]').first.click()
                        button = page.get_by_role('button', name='メモリ契約比較')
                        if not button.is_visible():
                            button.evaluate('e => { for (let p=e.parentElement; p; p=p.parentElement) if (p.tagName === "DETAILS") p.open=true }')
                        button.click()
                        table = page.locator('[data-table="bank-arbitration"]')
                        expect(table.locator('[data-state="accepted"]')).to_have_count(1)
                        expect(table.locator('[data-state="rejected"]')).to_have_count(1)
                        table.scroll_into_view_if_needed()
                        page.screenshot(path=str(args.out / f'memory-bank-fixture-{theme}.png'))
                        page.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
