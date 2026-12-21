"""Check RTL/pattern split and return to specification comparison."""
import os
from pathlib import Path
import re
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state="attached")
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            preset = page.locator('#compare-preset')
            preset.select_option('rtl-pattern')
            candidate = page.get_by_role('button', name='候補 RTL を表示（未承認）')
            expect(candidate).to_be_visible()
            candidate.click()
            expect(page.locator('#left-label')).to_have_text('01　未承認候補 RTL')
            expect(page.locator('#spec .row mark').first).to_be_attached()
            expect(page.locator('#verification article').first).to_be_attached()
            if os.environ.get('SAEL_CANDIDATE_EVIDENCE'):
                output=Path(os.environ['SAEL_CANDIDATE_EVIDENCE'])
                output.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(output/'candidate-dark.png'))
                menu=page.locator('details:has(#theme)')
                menu.locator('summary').click();page.locator('#theme').click()
                if menu.evaluate('el => el.open'):menu.locator('summary').click()
                page.screenshot(path=str(output/'candidate-light.png'))
                menu.locator('summary').click();page.locator('#theme').click()
                if menu.evaluate('el => el.open'):menu.locator('summary').click()
            page.locator('#follow').click()
            page.locator('#jump').select_option('REQ-FIFO-002')
            expect(candidate).to_be_visible()
            expect(page.locator('#spec .row mark')).to_have_count(0)
            page.locator('#follow').click()
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            candidate.click()
            page.get_by_role('button', name='候補表示を終了').click()
            expect(candidate).to_be_visible()
            page.get_by_role('button', name='RTL ファイルを選択').click()
            picker = page.locator('dialog[open][aria-label="左ペインのファイルを開く"]')
            if picker.is_visible():
                picker.locator('input').fill('sync_fifo.sv')
                picker.get_by_role('button', name='rtl/sync_fifo.sv', exact=False).first.click()
            expect(preset).to_have_value('rtl-pattern')
            expect(page.locator('#spec')).to_have_attribute('data-manual-tab', re.compile('ART-RTL'))
            expect(page.locator('#spec .row').first).to_be_attached()
            expect(page.locator('#verification article').first).to_be_attached()
            if os.environ.get("SAEL_UI_EVIDENCE"):
                output=Path(os.environ["SAEL_UI_EVIDENCE"])
                output.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(output/"rtl-pattern-dark.png"))
                menu=page.locator('details:has(#theme)')
                menu.locator('summary').click()
                page.locator('#theme').click()
                if menu.evaluate('el => el.open'):
                    menu.locator('summary').click()
                page.screenshot(path=str(output/"rtl-pattern-light.png"))
            preset.select_option('spec-rtl')
            expect(preset).to_have_value('spec-rtl')
            expect(page.locator('#spec .raw').first).to_be_attached()
            expect(page.locator('#rtl .row').first).to_be_attached()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
