"""Check downstream standing in the gap review using an isolated fixture."""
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
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        path = project / 'analysis/interaction-preview.json'
        data = json.loads(path.read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if any(
            'ANC-SPEC-003-A' in e['sourceAnchorRefs'] for e in c['expectations']))
        next(e for e in case['expectations'] if 'ANC-SPEC-003-A' in e['sourceAnchorRefs'])['value'] = ''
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
                        page = browser.new_page()
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details:has(#interaction-preview-open) > summary').click()
                        page.locator('#interaction-preview-open').click()
                        dialog = page.get_by_role('dialog', name='動作組合せ候補')
                        dialog.locator('[data-gap-group="undefined"]').click(timeout=30000)
                        dialog.get_by_role('button', name='手動レビュー').first.click()
                        detail = dialog.locator('[data-detail]')
                        expect(detail).to_contain_text('RTL・検証の対応状況')
                        expect(detail).to_contain_text('REQ-FIFO-003-A')
                        expect(detail).to_contain_text('実行結果は未評価')
                        detail.locator('form select').first.select_option('reject')
                        detail.get_by_placeholder('アンカー ID・行番号').fill('ANC-SPEC-003-A')
                        detail.get_by_role('button', name='仕様原文を検索').click()
                        detail.locator('button[type="button"]').filter(has_text='ANC-SPEC-003-A').click()
                        expect(detail.get_by_label('反証となる仕様原文アンカー ID')).to_have_value('ANC-SPEC-003-A')
                        expect(detail.locator('pre').filter(has_text='full')).to_be_visible()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
