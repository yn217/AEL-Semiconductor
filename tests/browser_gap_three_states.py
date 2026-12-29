"""Exercise distinct gap states and source return in an isolated project."""
import copy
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
from interaction_preview import gap_candidates


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        path = project / 'analysis/interaction-preview.json'
        data = json.loads(path.read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if any(
            'ANC-SPEC-003-A' in e['sourceAnchorRefs'] for e in c['expectations']))
        original = next(e for e in case['expectations'] if 'ANC-SPEC-003-A' in e['sourceAnchorRefs'])
        original['value'] = '0'
        competing = copy.deepcopy(original)
        competing.update(id='EXP-GAP-CONFLICT', value='1')
        missing = copy.deepcopy(original)
        missing.update(id='EXP-GAP-MISSING', value='', sourceAnchorRefs=[])
        case['expectations'].extend([competing, missing])
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            model = server.state.versions[0]
            gaps = gap_candidates(model)
            selected = {group: next(g for g in gaps if g['group'] == group and case['id'] in g['caseRefs'])
                        for group in ('undefined', 'basis_unconfirmed', 'conflict')}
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
                        detail = dialog.locator('[data-detail]')
                        for group, gap in selected.items():
                            button = dialog.locator(f'[data-gap-group="{group}"]')
                            button.focus()
                            page.keyboard.press('Enter')
                            expect(button).to_have_attribute('aria-pressed', 'true')
                            form = dialog.get_by_role('form', name='候補の絞り込み')
                            form.get_by_label('診断種別').fill(gap['code'])
                            form.get_by_role('button', name='絞り込む').click()
                            item = dialog.locator(f'[data-gap-id="{gap["id"]}"]')
                            item.focus()
                            page.keyboard.press('Enter')
                            if group == 'conflict':
                                expect(detail).to_contain_text('期待は自動採用しません')
                                expect(detail.locator('table')).to_be_visible()
                            elif group == 'basis_unconfirmed':
                                expect(detail).to_contain_text('根拠未確認です。仕様欠落とは判定しません')
                            else:
                                expect(detail).to_contain_text('未定義の候補')
                            if group == 'conflict':
                                source = detail.locator('[data-source-anchor] summary').first
                                source.focus()
                                page.keyboard.press('Enter')
                                jump = detail.get_by_role('button', name='原文へ移動').first
                                jump.focus()
                                page.keyboard.press('Enter')
                                expect(dialog).to_be_hidden()
                                page.get_by_role('button', name='仕様不足レビューへ戻る').focus()
                                page.keyboard.press('Enter')
                                expect(item).to_be_focused(timeout=30000)
                                expect(detail.locator('[data-source-anchor]').first).to_have_attribute('open', '')
                                expect(form.get_by_label('診断種別')).to_have_value(gap['code'])
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
