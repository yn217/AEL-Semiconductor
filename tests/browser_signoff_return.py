"""Check gate blocker navigation and fresh evaluation on return."""
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright


class Handler(SimpleHTTPRequestHandler):
    extensions_map = dict(SimpleHTTPRequestHandler.extensions_map, **{
        '.js': 'text/javascript', '.mjs': 'text/javascript'})


def main():
    root = Path(__file__).resolve().parents[1] / 'viewer'
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(root))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page()
            page.route('**/test-signoff', lambda r: r.fulfill(content_type='text/html', body='<button id="open">Open</button>'))
            calls = []
            def api(route):
                calls.append(route.request.post_data_json)
                route.fulfill(json={
                    'snapshotId': 'S', 'profileId': 'P',
                    'report': {'overall': 'incomplete', 'baseline': {'snapshotId': 'S'}},
                    'table': [{'ip': 'IP', 'profile': 'P', 'gateRef': 'G1', 'status': 'incomplete',
                               'unmet': ['O1'], 'evidenceRefs': [], 'riskRefs': []}],
                    'details': {'G1': [{'obligationRef': 'O1', 'checkpointRef': 'C1', 'sourceAnchor': 'A1'}]}})
            page.route('**/api/v1/signoff-preview', api)
            page.goto(f'http://127.0.0.1:{server.server_port}/test-signoff')
            page.evaluate("""async () => {
              const {setupVerificationSignoff}=await import('/features/verification-plan/verification-signoff.mjs');
              setupVerificationSignoff(document.querySelector('#open'),{
                request:fetch,snapshot:{snapshotId:'S',profileId:'P'},jump:async ref=>{window.jumped=ref;return true}})
            }""")
            page.locator('#open').click()
            dialog = page.locator('#verification-signoff-view')
            dialog.locator('[data-file]').set_input_files({
                'name': 'gate.json', 'mimeType': 'application/json', 'buffer': b'{}'})
            dialog.locator('[data-evaluate]').click()
            dialog.get_by_text('G1', exact=True).click()
            dialog.get_by_role('button', name='義務 O1').click()
            dialog.get_by_role('button', name='checkpoint C1').click()
            dialog.get_by_role('button', name='仕様原文 A1').click()
            expect(dialog).not_to_be_visible()
            assert page.evaluate('window.jumped') == 'A1'
            page.get_by_role('button', name='Sign-off ゲートへ戻り再評価').click()
            expect(dialog.locator('p[data-status]')).to_contain_text('未完了')
            assert len(calls) == 2
        finally:
            browser.close()
            server.shutdown()


if __name__ == '__main__':
    main()
