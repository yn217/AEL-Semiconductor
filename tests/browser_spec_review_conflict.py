"""Two reviewers of the same obligation must explicitly reconcile versions."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from browser_pattern_sections import fixture_server


def open_review(page, url):
    page.goto(url)
    page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached', timeout=60000)
    button = page.locator('button').filter(has_text='仕様レビュー')
    button.wait_for(state='attached', timeout=60000)
    menu = page.locator('details.command-menu').filter(has=button)
    if menu.count() and not menu.evaluate('e => e.open'):
        menu.locator('summary').click()
    button.click()
    dialog = page.locator('dialog[open]').filter(has=page.locator('[data-save-next]'))
    dialog.locator('[data-obligation]').first.wait_for(timeout=15000)
    return dialog


def main():
    with fixture_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            first, second = browser.new_page(), browser.new_page()
            a, b = open_review(first, url), open_review(second, url)
            assert a.locator('[data-obligation][aria-current=true]').get_attribute('data-obligation') == \
                b.locator('[data-obligation][aria-current=true]').get_attribute('data-obligation')
            a.locator('[data-reason]').fill('First review')
            b.locator('[data-reason]').fill('Second draft')
            a.locator('[data-confirm]').check()
            a.locator('[data-save]').click()
            expect(a.locator('[data-status]')).to_contain_text('記録しました')
            b.locator('[data-confirm]').check()
            b.locator('[data-save]').click()
            expect(b.locator('[data-conflict-detail]')).to_contain_text('First review')
            expect(b.locator('[data-reason]')).to_have_value('Second draft')
            if os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(os.environ['SAEL_UI_EVIDENCE'])
                directory.mkdir(parents=True, exist_ok=True)
                for theme in ('dark', 'light'):
                    second.evaluate("(theme) => document.body.classList.toggle('light', theme === 'light')", theme)
                    second.screenshot(path=str(directory / ('review-conflict-' + theme + '.png')))
            b.locator('[data-rebase]').click()
            expect(b.locator('[data-confirm]')).not_to_be_checked()
            expect(b.locator('[data-conflict]')).to_be_hidden()
            expect(b.locator('[data-reason]')).to_have_value('Second draft')
            b.locator('[data-confirm]').check()
            b.locator('[data-save]').click()
            expect(b.locator('[data-status]')).to_contain_text('記録しました')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
