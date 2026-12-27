"""Check gap list -> source -> back to the same list position and focus, by keyboard."""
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
                        group = dialog.locator('[data-gap-group="undefined"]')
                        group.focus()
                        page.keyboard.press('ArrowRight')
                        expect(dialog.locator('[data-gap-group="spec_missing"]')).to_be_focused()
                        page.keyboard.press('Home')
                        expect(group).to_be_focused()
                        page.keyboard.press('Enter')
                        item = dialog.locator('[data-gap-id]').first
                        gap_id = item.get_attribute('data-gap-id')
                        item.focus()
                        page.keyboard.press('Enter')
                        detail = dialog.locator('[data-detail]')
                        expect(detail).to_contain_text('未定義の候補')
                        disclosure = detail.locator('summary').first
                        disclosure.focus()
                        page.keyboard.press('Enter')
                        source = detail.get_by_role('button', name='原文へ').first
                        source.focus()
                        page.keyboard.press('Enter')
                        expect(dialog).to_be_hidden()
                        expect(page.locator('#spec')).to_be_focused()
                        page.get_by_role('button', name='仕様不足レビューへ戻る').focus()
                        page.keyboard.press('Enter')
                        expect(item).to_be_focused(timeout=30000)
                        expect(detail).to_contain_text('未定義の候補')
                        expect(detail.locator('details').first).to_have_attribute('open', '')
                        dialog.get_by_role('button', name='手動レビュー').first.focus()
                        page.keyboard.press('Enter')
                        detail = dialog.locator('[data-detail]')
                        expect(detail.locator('form')).to_be_visible()
                        detail.locator('summary').first.focus()
                        if not detail.locator('details').first.evaluate('e => e.open'):
                            page.keyboard.press('Enter')
                        detail.get_by_role('button', name='原文へ').first.focus()
                        page.keyboard.press('Enter')
                        expect(dialog).to_be_hidden()
                        page.get_by_role('button', name='仕様不足レビューへ戻る').focus()
                        page.keyboard.press('Enter')
                        expect(dialog).to_be_visible()
                        expect(dialog.locator('[data-gap-group="undefined"]')).to_have_attribute('aria-pressed', 'true')
                        expect(dialog.locator(f'[data-gap-id="{gap_id}"]')).to_be_focused(timeout=30000)
                        expect(detail.locator('form')).to_be_visible()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
