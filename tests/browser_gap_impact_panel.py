"""Check the impact panel for one saved expectation fix in an isolated fixture."""
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def count_of(text, label):
    match = re.search(re.escape(label) + r' \((\d+)件\)', text)
    if not match:
        raise AssertionError(f'{label} の件数が表示されていません')
    return int(match.group(1))


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        path = project / 'analysis/interaction-preview.json'
        data = json.loads(path.read_text(encoding='utf8'))
        case = next(c for c in data['cases'] if any(
            'ANC-SPEC-003-A' in e['sourceAnchorRefs'] for e in c['expectations']))
        expectation = next(e for e in case['expectations'] if 'ANC-SPEC-003-A' in e['sourceAnchorRefs'])
        expectation['value'] = ''
        expectation_id = expectation['id']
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
                        dialog.locator('button[data-left="WRITE"][data-right="READ"], '
                                       'button[data-left="READ"][data-right="WRITE"]').first.click(timeout=30000)
                        dialog.locator('[data-cases] button').filter(has_text=case['id']).first.click(timeout=30000)
                        dialog.locator(f'[data-expectation="{expectation_id}"]').first.click(timeout=30000)
                        detail = dialog.locator('[data-detail]')
                        detail.get_by_role('button', name='ANC-SPEC-003-A · 修正案を編集').click()
                        detail.get_by_label('修正後の原文案', exact=True).fill('full and empty flags are both checked')
                        detail.get_by_label('理由', exact=True).fill('影響範囲の画面確認')
                        detail.get_by_role('button', name='修正案を保存').click()
                        expect(detail).to_contain_text('原文は未変更です')
                        detail.get_by_role('button', name='影響範囲を表示').click()
                        impact = detail.locator('section').filter(has_text='影響範囲(候補・未評価)')
                        expect(impact).to_contain_text('影響範囲(候補・未評価)')
                        expect(impact).to_contain_text('実行結果: 未評価')
                        expect(impact).to_contain_text('RTL · ')
                        expect(impact).to_contain_text('検証 · ')
                        evidence = ROOT / 'evidence/browser'
                        evidence.mkdir(parents=True, exist_ok=True)
                        for light in (False, True):
                            page.evaluate("""light => {
                              if(document.body.classList.contains('light') !== light)
                                document.getElementById('theme').click()
                            }""", light)
                            detail.screenshot(path=str(evidence / ('gap-draft-work-' + ('light' if light else 'dark') + '.png')))
                        text = impact.inner_text()
                        requirements = count_of(text, '要求')
                        obligations = count_of(text, '検証義務')
                        patterns = count_of(text, '検証パターン')
                        if requirements < 1 or obligations < 2 or patterns < 1:
                            raise AssertionError(
                                f'1つの修正から複数義務・パタンが表示されていません: '
                                f'要求{requirements} 義務{obligations} パタン{patterns}')
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
