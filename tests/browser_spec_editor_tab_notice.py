"""A change in another tab must preserve the current specification draft."""
from playwright.sync_api import sync_playwright, expect
from browser_pattern_sections import fixture_server


def main():
    with fixture_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            context = browser.new_context()
            page = context.new_page(); page.goto(url, wait_until='domcontentloaded'); page.set_default_timeout(15000)
            launch=page.get_by_role('button', name='仕様書作成エディタ', exact=True, include_hidden=True)
            launch.wait_for(state='attached',timeout=30000)
            launch.evaluate('(b)=>b.click()')
            page.get_by_role('dialog').filter(has_text='仕様原文を選択').get_by_role('button', name='編集を開始').click()
            dialog = page.locator('#spec-editor-dialog')
            dialog.locator('[data-element-id][data-editable="true"]').first.click()
            dialog.get_by_role('button', name='原文を編集').click()
            dialog.get_by_label('選択した原文の置換候補').fill('Keep this draft')
            dialog.get_by_role('button', name='Draft に反映').click()
            other = context.new_page(); other.goto(url+'services/connection.mjs')
            other.evaluate("localStorage.setItem('sael:work-change:v1', JSON.stringify({version:1,nonce:'other-tab'}))")
            expect(dialog.get_by_role('status').filter(has_text='別タブで変更')).to_be_visible()
            dialog.locator('[data-action="diff"]').click()
            expect(dialog).to_contain_text('Keep this draft')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
