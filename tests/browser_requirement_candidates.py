"""Verify condition-only RTL candidates in the actual Workbench."""
from pathlib import Path
from threading import Thread
import os
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1920, 'height': 1080})
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            page.locator('#jump').select_option('REQ-FIFO-002')
            page.locator('#spec-trace-open').click()
            dialog = page.locator('#source-search')
            dialog.locator('[data-trace] [name=module]').fill('sync_fifo')
            checks = []
            page.on('request', lambda request: checks.append(request.url) if 'checkSignal=' in request.url else None)
            dialog.get_by_role('button', name='対応候補を検索').click()
            expect(dialog.locator('[data-results] strong').filter(has_text='empty · 条件').first).to_be_visible()
            assert not checks
            evidence = dialog.locator('details').filter(has=page.locator('summary', has_text='二値条件の照合')).first
            expect(evidence.locator('p')).to_have_count(0)
            evidence.locator('summary').click()
            expect(evidence.get_by_text('同名信号を独立した1ビット入力と仮定。', exact=False)).to_be_visible()
            expect(evidence.get_by_text('AC-01 ·', exact=False).first).to_be_visible()
            assert len(checks) == 1
            count = evidence.locator('p').count()
            evidence.locator('summary').click()
            evidence.locator('summary').click()
            expect(evidence.locator('p')).to_have_count(count)
            assert len(checks) == 1
            bundle = dialog.locator('details').filter(has_text='候補箇所の組合せ · AC-01')
            bundle.locator('summary').click()
            expect(bundle.get_by_text('構文上の候補です。意味・接続・時刻の一致は未確認です。', exact=False)).to_be_visible()
            expect(bundle.get_by_role('button').first).to_be_visible()
            bundle.get_by_role('button').first.click()
            compare = dialog.locator('.candidate-compare')
            expect(compare.get_by_text('候補 1 /', exact=False)).to_be_visible()
            sync = compare.get_by_role('button', name='アンカー同期スクロール', exact=True)
            expect(sync).to_have_attribute('aria-pressed', 'false')
            sync.click()
            expect(sync).to_have_attribute('aria-pressed', 'true')
            compare.get_by_role('button', name='次の候補').click()
            expect(compare.get_by_text('候補 2 /', exact=False)).to_be_visible()
            expect(sync).to_have_attribute('aria-pressed', 'true')
            compare.get_by_role('button', name='前の候補').click()
            expect(compare.get_by_text('候補 1 /', exact=False)).to_be_visible()
            sync.click()
            expect(sync).to_have_attribute('aria-pressed', 'false')
            compare.get_by_role('button', name='比較を閉じる').click()
            dialog.get_by_role('button', name='条件を読むRTLを探す · AC-01').click()
            expect(dialog.get_by_text('条件識別子 · empty, rd_en, rst_n')).to_be_visible()
            dialog.locator('[data-close]').click()
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            page.locator('#spec-trace-open').click()
            dialog.locator('[data-trace] [name=module]').fill('sync_fifo')
            dialog.get_by_role('button', name='対応候補を検索').click()
            dialog.get_by_role('button', name='条件を読むRTLを探す · AC-01').click()
            expect(dialog.get_by_text('仮の対応 · wr_accept ↔ wr_accept（未承認）').first).to_be_attached()
            dialog.get_by_role('button', name='並べて確認').first.click()
            compare = dialog.locator('.candidate-compare')
            expect(compare.locator('.candidate-compare-columns section')).to_have_count(2)
            expect(compare.locator('pre mark').first).to_be_visible()
            expect(compare.locator('pre mark').nth(1)).to_be_visible()
            if os.environ.get('SAEL_UI_EVIDENCE'):
                out = Path(os.environ['SAEL_UI_EVIDENCE']); out.mkdir(parents=True, exist_ok=True)
                compare.get_by_role('button', name='アンカー同期スクロール', exact=True).click()
                page.screenshot(path=str(out / 'dark.png'))
                dialog.locator('[data-close]').click()
                page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open = true')
                page.locator('#theme').click()
                page.locator('#spec-trace-open').click()
                dialog.locator('[data-trace] [name=module]').fill('sync_fifo')
                dialog.get_by_role('button', name='対応候補を検索').click()
                dialog.get_by_role('button', name='条件を読むRTLを探す · AC-01').click()
                expect(dialog.get_by_text('条件識別子 · full, rst_n, wr_en')).to_be_visible()
                expect(dialog.get_by_text('仮の対応 · wr_accept ↔ wr_accept（未承認）').first).to_be_attached()
                dialog.get_by_role('button', name='並べて確認').first.click()
                expect(dialog.locator('.candidate-compare pre mark').nth(1)).to_be_visible()
                compare.get_by_role('button', name='アンカー同期スクロール', exact=True).click()
                page.screenshot(path=str(out / 'light.png'))
            # Opening a candidate must navigate to the actual source without approving it.
            compare.locator('.candidate-compare-columns section').nth(1).get_by_role(
                'button', name='ワークベンチで原文を開く').click()
            expect(dialog).not_to_be_visible()
            expect(page.locator('#rtl .selected').first).to_be_visible()
            # Exercise the bounded long-line control independently of fixture content.
            page.evaluate('''async () => {
              const {createCandidateCompare}=await import('/features/spec-rtl/candidate-compare.mjs');
              const dialog=document.createElement('dialog'), results=document.createElement('div');
              dialog.id='long-preview-test';dialog.append(results);document.body.append(dialog);dialog.showModal();
              const span={startLine:1,startColumn:5001,endLine:1,endColumn:5003};
              window.previewCounts={};
              const other={startLine:1,startColumn:2,endLine:1,endColumn:5};
              const widget=createCandidateCompare({dialog,results,sources:[
                {anchorId:'a',artifact:'s',span},{anchorId:'b',artifact:'s',span:other}],
                getArtifact:id=>({id,hash:'h'}),session:'test',signal:new AbortController().signal,
                request:async url=>{
                  const key=new URL(url,location.href).searchParams.get('artifact');
                  if(url.includes('source-preview'))window.previewCounts[key]=(window.previewCounts[key]||0)+1;
                  return {ok:true,json:async()=>url.includes('source-columns')?
                    {text:'x'.repeat(128)+'😀乙',next:9000}:{rows:['prefix'],truncated:[1]}};
                }});
              window.showPreviewAgain=()=>widget.show({artifact:'r',span});
              widget.show({artifact:'r',span});
            }''')
            long = page.locator('#long-preview-test .candidate-long-lines').first
            expect(long.locator('mark')).to_have_text('😀乙')
            secondary = page.locator('#long-preview-test .candidate-secondary')
            expect(secondary).to_have_text('ref')
            if os.environ.get('SAEL_UI_EVIDENCE'):
                out = Path(os.environ['SAEL_UI_EVIDENCE'])
                for theme in ('dark', 'light'):
                    page.evaluate("(light) => document.body.classList.toggle('light', light)", theme == 'light')
                    page.screenshot(path=str(out / f'multiple-source-{theme}.png'))
            page.locator('#long-preview-test select[aria-label="比較する仕様範囲"]').select_option('b')
            expect(page.locator('#long-preview-test .candidate-compare-columns section').first.locator('pre').first.locator('mark')).to_have_text('ref')
            page.locator('#long-preview-test select[aria-label="比較する仕様範囲"]').select_option('a')
            expect(long.locator('mark')).to_have_text('😀乙')
            long.get_by_role('button', name='次の列').click()
            expect(long.get_by_text('L1 · 列 9000')).to_be_visible()
            page.evaluate('window.showPreviewAgain()')
            expect(page.locator('#long-preview-test .candidate-compare pre mark').first).to_be_visible()
            assert page.evaluate('window.previewCounts') == {'s': 1, 'r': 1}
        finally:
            browser.close()
            server.shutdown()


if __name__ == '__main__':
    main()
