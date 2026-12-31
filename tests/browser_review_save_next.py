from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect
from browser_compare_scroll import local_server

ROOT=Path(__file__).resolve().parents[1]

def main():
    with TemporaryDirectory() as directory:
        project=Path(directory)/'fifo'
        shutil.copytree(ROOT/'examples/sync_fifo',project,
            ignore=shutil.ignore_patterns('.sael-cache','.sael-workbench','*.sqlite3'))
        with local_server(project) as url, sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            try:
                page=browser.new_page()
                page.goto(url)
                page.locator('#review-open').click()
                page.locator('#review-global').click()
                rows=page.locator('#review-global-items button[data-trace-id]')
                rows.first.wait_for()
                for i in range(min(10,rows.count()-1)):
                    rows.nth(i).click()
                    page.locator('#review-reason').fill('原文と対象を確認')
                    page.locator('#review-confirm').check()
                    if page.locator('#review-approve-next').is_enabled():break
                else:raise AssertionError('No approvable adjacent review targets')
                next_id=rows.nth(i+1).get_attribute('data-trace-id')
                page.locator('#review-approve-next').click()
                expect(page.locator('#review-target')).to_have_value(next_id,timeout=30000)
                expect(page.locator('#review-confirm')).not_to_be_checked()
            finally:
                browser.close()

if __name__=='__main__':
    main()
