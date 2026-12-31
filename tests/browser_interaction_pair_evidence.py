"""Compare declared transactions and resources in a local interaction fixture."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        path = project / 'analysis/interaction-preview.json'
        data = json.loads(path.read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-02')
        case['occurrences'][0].update(transactionLabel='T1', resourceLabel='a')
        case['occurrences'][1].update(transactionLabel='T2', resourceLabel='b')
        case['resourceBindings'] = [dict(label=label, resourceRef='line', coordinates=dict(index=index))
                                    for label, index in [('a', 1), ('alias', 1), ('b', 2)]]
        case['resourceRelations'] = [dict(leftLabel='alias', rightLabel='b', kind='distinct')]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1600, 'height': 900})
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        menu = page.locator('details:has(#interaction-preview-open)')
                        menu.locator('summary').click()
                        page.locator('#interaction-preview-open').click()
                        dialog = page.get_by_role('dialog', name='動作組合せ候補')
                        dialog.locator('[data-left=READ][data-right=WRITE]').click(timeout=20000)
                        dialog.locator('[data-kind=before]').click()
                        dialog.get_by_role('button', name='OPC-FIFO-02', exact=False).first.click()
                        panel = dialog.get_by_text('動作ペアの時刻・transaction・資源を比較', exact=True)
                        panel.click()
                        result = panel.locator('..').locator('[data-pair-result]')
                        expect(result).to_contain_text('時刻 Aが先 · transaction 別')
                        expect(result).to_contain_text('資源 別')
                        dialog.get_by_label('動作ペア A').select_option('W')
                        dialog.get_by_label('動作ペア B').select_option('R')
                        expect(result).to_contain_text('時刻 Bが先 · transaction 別')
                        expect(result).to_contain_text('資源 別')
                        out = ROOT / 'evidence/browser/interaction-coordinate-pair'
                        out.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(out / 'dark.png'))
                        dialog.locator('[data-close]').first.click()
                        theme = page.locator('#theme')
                        menu = page.locator('details.command-menu').filter(has=theme)
                        if not menu.evaluate('e => e.open'):
                            menu.locator('summary').click()
                        theme.click()
                        menu = page.locator('details:has(#interaction-preview-open)')
                        if not menu.evaluate('e => e.open'):
                            menu.locator('summary').click()
                        page.locator('#interaction-preview-open').click()
                        dialog.locator('[data-left=READ][data-right=WRITE]').click()
                        dialog.locator('[data-kind=before]').click()
                        dialog.get_by_role('button', name='OPC-FIFO-02', exact=False).first.click()
                        dialog.get_by_text('動作ペアの時刻・transaction・資源を比較', exact=True).click()
                        expect(dialog.locator('[data-pair-result]')).to_contain_text('資源 別')
                        page.screenshot(path=str(out / 'light.png'))
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
