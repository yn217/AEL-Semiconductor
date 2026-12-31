"""Import a source-checked answer through the actual local review API."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server
import model_loader

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        model = model_loader.load(project)
        trace = model.records['TR-RTL-001']
        anchor = trace['anchors'][0]['anchorId']
        span = model.anchor_spans[anchor]
        source = model.sources[model.records[anchor]['artifact']]
        quote = source.range_text(span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 4000)
        answer = dict(snapshotId=model.snapshot_id, profileId=model.profile, requirementId=trace['from']['id'],
                      targetRefs=[trace['id']], modelLabel='fixture', verdict='supported', summary='根拠確認候補',
                      limitations=['検証実行は未確認'], findings=[dict(anchorId=anchor, quote=quote,
                      category='condition', severity='low', issue='条件', impact='要確認')])
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport=dict(width=1600, height=1000))
                page.goto(url, wait_until='domcontentloaded', timeout=120000)
                page.locator('#jump').select_option(answer['requirementId'], timeout=60000)
                page.locator('#ai-open').evaluate('(el) => el.click()')
                dialog = page.get_by_role('dialog', name='AI設計候補の処理')
                dialog.get_by_text('手動質問の根拠パッケージ').click()
                dialog.get_by_label('質問', exact=True).fill('条件と反証を確認してください')
                dialog.get_by_label('対象リンク ID（任意）').fill(trace['id'])
                dialog.get_by_role('button', name='質問と根拠を確認').click()
                expect(dialog.get_by_role('button', name='確認した JSON を保存')).to_be_enabled()
                if output := os.environ.get('SAEL_QUESTION_EVIDENCE'):
                    folder = Path(output)
                    folder.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(folder / 'dark.png'))
                    page.locator('#theme').evaluate('(el) => el.click()')
                    page.screenshot(path=str(folder / 'light.png'))
                    page.locator('#theme').evaluate('(el) => el.click()')
                with page.expect_download() as download:
                    dialog.get_by_role('button', name='確認した JSON を保存').click()
                exported = json.loads(Path(download.value.path()).read_text(encoding='utf8'))
                assert exported['answerTemplate']['requirementId'] == answer['requirementId']
                assert any(c['anchorId'] == anchor for c in exported['bundle']['citations'])
                dialog.get_by_text('手動回答の検査・判断一覧へ表示').click()
                dialog.get_by_label('回答 JSON').fill(json.dumps(answer, ensure_ascii=False))
                dialog.get_by_role('button', name='ローカルで根拠を検査').click()
                expect(dialog.get_by_role('button', name='AI判断一覧へ表示')).to_be_enabled()
                dialog.get_by_role('button', name='AI判断一覧へ表示').click()
                dock = page.locator('#ai-review-dock')
                expect(dock).to_contain_text('根拠確認候補')
                if output := os.environ.get('SAEL_UI_EVIDENCE'):
                    folder = Path(output)
                    folder.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(folder / 'dark.png'))
                    page.locator('details').filter(has=page.locator('#theme')).first.locator('summary').click()
                    page.locator('#theme').click()
                    page.screenshot(path=str(folder / 'light.png'))
                page.locator('#ai-open').evaluate('(el) => el.click()')
                dialog.get_by_text('手動回答の検査・判断一覧へ表示').evaluate('(el) => { el.parentElement.open=true }')
                dialog.get_by_label('回答 JSON').fill('private draft')
                revoked = page.evaluate("""() => {
                  const input=document.querySelector('#task-dialog textarea')
                  const check=[...document.querySelectorAll('#task-dialog button')].find(b=>b.textContent==='ローカルで根拠を検査')
                  window.dispatchEvent(new Event('sael:permission-revoked'))
                  return {value:input.value,disabled:check.disabled}
                }""")
                assert revoked == dict(value='', disabled=True), revoked
            finally:
                browser.close()


if __name__ == '__main__':
    main()
