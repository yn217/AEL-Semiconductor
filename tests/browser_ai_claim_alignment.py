"""Verify source-based claim comparison in the AI dock with local fixture answers."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from browser_pattern_sections import fixture_server


def main():
    with fixture_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport=dict(width=1440, height=900))
            page.goto(url)
            page.wait_for_function("() => document.querySelector('#jump')?.value")
            page.locator('#ai-dock-toggle').click()
            page.evaluate("""async () => {
              const s=await (await fetch('/api/snapshot')).json()
              const base={snapshotId:s.snapshotId,profileId:s.profileId,requirementId:document.querySelector('#jump').value,
                targetId:'T',inputDigest:'d',sourceScopeDigest:'scope',verdict:'supported',findings:[]}
              for(const [modelId,claims] of [['A',[{stableId:'A1',statement:'Reset条件と効果',anchors:[{anchorId:'S',quote:'reset'}]}]],
                ['B',[{stableId:'B1',statement:'Reset条件',anchors:[{anchorId:'S',quote:'reset'}]},
                       {stableId:'B2',statement:'Reset効果',anchors:[{anchorId:'S',quote:'reset'}]}]]])
                window.dispatchEvent(new CustomEvent('sael:ai-review',{detail:{...base,modelId,claims,
                  passId:modelId,reviewRole:modelId==='B'?'independent_review':'generation'}}))
            }""")
            dock = page.locator('#ai-review-dock')
            dock.get_by_role('button', name='新しい回答を表示').click()
            expect(dock.get_by_text('独立回答を個別表示中')).to_be_visible()
            expect(dock.get_by_text('Reset効果')).to_have_count(0)
            if output := os.environ.get('SAEL_BLIND_EVIDENCE'):
                folder = Path(output)
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(folder / 'dark.png'))
                page.locator('details').filter(has=page.locator('#theme')).first.locator('summary').click()
                page.locator('#theme').click()
                page.screenshot(path=str(folder / 'light.png'))
            dock.get_by_role('button', name='独立回答の比較を開始').click()
            expect(dock.get_by_text('共通根拠による対応候補', exact=False)).to_be_visible()
            if output := os.environ.get('SAEL_UI_EVIDENCE'):
                folder = Path(output)
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(folder / 'dark.png'))
                page.locator('details').filter(has=page.locator('#theme')).first.locator('summary').click()
                page.locator('#theme').click()
                page.screenshot(path=str(folder / 'light.png'))
            dock.get_by_role('button', name='原文先行 OFF').click()
            dock.locator('textarea').first.fill('原文から初期判断')
            dock.get_by_role('button', name='初期判断を記録').click()
            dock.get_by_role('button', name='AI判断を表示').click()
            dock.locator('textarea').first.fill('開示後の判断')
            dock.get_by_role('button', name='開示後の判断を記録').first.click()
            dock.get_by_role('button', name='判断の改訂を開始').first.click()
            dock.locator('textarea').first.fill('再検討した判断')
            dock.get_by_role('button', name='開示後の判断を記録').first.click()
            expect(dock.get_by_text('記録済み', exact=False).filter(has_text='再検討した判断')).to_be_visible()
            if output := os.environ.get('SAEL_HUMAN_FIRST_EVIDENCE'):
                folder = Path(output)
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(folder / 'dark.png'))
                page.locator('details').filter(has=page.locator('#theme')).first.locator('summary').click()
                page.locator('#theme').click()
                page.screenshot(path=str(folder / 'light.png'))
        finally:
            browser.close()


if __name__ == '__main__':
    main()
