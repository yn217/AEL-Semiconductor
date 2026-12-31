"""Focused browser check of opt-in session draft retention."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from browser_pattern_sections import fixture_server


def main():
    out = Path('evidence/browser/spec-draft-autosave')
    out.mkdir(parents=True, exist_ok=True)
    with fixture_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_EXECUTABLE'),
                                     channel=None if os.environ.get('CHROMIUM_EXECUTABLE') else 'msedge',
                                     headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.on('dialog', lambda dialog: dialog.accept())
            page.goto(url, wait_until='domcontentloaded')
            launch = page.get_by_role('button', name='仕様書作成エディタ', exact=True, include_hidden=True)
            launch.wait_for(state='attached', timeout=30000)
            page.wait_for_timeout(2000)
            for theme in ('light', 'dark'):
                if theme == 'dark':
                    page.locator('summary').filter(has_text='表示').first.click()
                    page.locator('#theme').click()
                launch.evaluate('(b)=>b.click()')
                picker = page.get_by_role('dialog').filter(has_text='仕様原文を選択')
                expect(picker).to_be_visible()
                picker.get_by_role('button', name='編集を開始').click()
                dialog = page.locator('#spec-editor-dialog')
                expect(dialog).to_be_visible()
                dialog.get_by_label('このタブで Draft を自動保持').check()
                dialog.locator('[data-element-id][data-editable="true"]').first.click()
                dialog.get_by_role('button', name='原文を編集').click()
                dialog.get_by_label('選択した原文の置換候補').fill('Autosave verification')
                dialog.get_by_role('button', name='Draft に反映').click()
                expect(dialog.get_by_role('status').filter(has_text='保持済み').first).to_be_visible(timeout=10000)
                page.screenshot(path=str(out / (theme + '.png')))
                dialog.get_by_role('button', name='閉じる').click()
                dialog.get_by_role('button', name='破棄', exact=True).click()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
