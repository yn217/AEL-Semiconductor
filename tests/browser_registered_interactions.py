"""Exercise registered interaction data in the real workbench."""
import json
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    cases = json.loads((ROOT / 'tests/contracts/combination-schema-cases.json').read_text('utf8'))['cases']
    with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = ROOT / 'examples/sync_fifo'
        server.state = serve.State(server)
        server.state.refresh()
        model = server.state.versions[0]
        for kind in ('OperationDefinition', 'InteractionCase'):
            model.by_kind[kind].extend(c['record'] for c in cases if c['valid'] and c['record']['kind'] == kind)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1600, 'height': 900})
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.locator('details:has(#interaction-preview-open) > summary').click()
                    page.locator('#interaction-preview-open').click()
                    dialog = page.get_by_role('dialog', name='動作組合せ候補')
                    cell = dialog.locator('[data-left][data-right]:enabled').first
                    expect(cell).to_be_visible(timeout=30000)
                    cell.click()
                    dialog.get_by_role('button', name='IC-FIFO-FULL', exact=False).first.click()
                    expect(dialog.locator('[data-expectation]').first).to_be_visible(timeout=30000)
                    context = dialog.get_by_text('登録された初期条件・資源')
                    context.click()
                    expect(dialog.get_by_text('RES-QUEUE', exact=False).first).to_be_visible()
                    expect(dialog.get_by_role('button', name='動作・時間関係の候補を編集')).to_have_count(0)
                    expect(dialog.locator('[data-draft-view]')).to_be_disabled()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
