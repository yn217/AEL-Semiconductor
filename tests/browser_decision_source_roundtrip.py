"""Check decision-cell evidence navigation and retained context."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
            for mode in ('snapshot', 'profile'):
                page.evaluate("mode => {const q=new URLSearchParams(location.hash.slice(1));"
                              "const context={snapshotId:mode==='snapshot'?'stale':q.get('rev'),"
                              "profileId:mode==='profile'?'other':q.get('profile')};"
                              "window.dispatchEvent(new CustomEvent('sael:source-jump',"
                              "{detail:{sourceContext:context}}))}", mode)
                expect(page.locator('#notice')).to_contain_text('再読込')
            menu = page.locator("details:has(#decision-preview-open) > summary")
            menu.click()
            page.locator("#decision-preview-open").click()
            dialog = page.get_by_role("dialog", name="決定表の候補評価")
            cell = dialog.locator("tbody td button").first
            expect(cell).to_be_visible(timeout=30000)
            case_id = cell.locator("xpath=ancestor::tr").get_attribute("data-case-id")
            cell.click()
            source = dialog.locator("[data-detail]").get_by_role("button", name="原文へ").first
            expect(source).to_be_enabled()
            source.click()
            expect(dialog).to_be_hidden()
            expect(page.locator('#selection-context')).to_contain_text(case_id)
            if os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(os.environ['SAEL_UI_EVIDENCE'])
                directory.mkdir(parents=True, exist_ok=True)
                for theme in ('dark', 'light'):
                    page.evaluate("(theme) => document.body.classList.toggle('light', theme === 'light')", theme)
                    page.screenshot(path=str(directory / ('condition-source-' + theme + '.png')))
            if not page.locator("#decision-preview-open").is_visible():
                menu.click()
            page.locator("#decision-preview-open").click()
            expect(dialog).to_be_visible()
            expect(dialog.locator(f'tr[data-case-id="{case_id}"]')).to_be_attached(timeout=30000)
            expect(dialog.locator("[data-detail]")).not_to_be_empty()
            row_id = dialog.locator(f'tr[data-case-id="{case_id}"] td').first
            row_id.click()
            row_source = dialog.locator("[data-detail]").get_by_role("button", name="原文へ").first
            expect(row_source).to_be_enabled()
            row_source.click()
            expect(dialog).to_be_hidden()
            if not page.locator("#decision-preview-open").is_visible():
                menu.click()
            page.locator("#decision-preview-open").click()
            expect(dialog).to_be_visible()
            expect(dialog.locator(f'tr[data-case-id="{case_id}"]')).to_be_attached(timeout=30000)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
