"""Check rendered and raw specification comment visibility."""
from browser_compare_scroll import local_server
from playwright.sync_api import expect, sync_playwright


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            comments = page.locator('#spec .md-comment')
            expect(comments.first).to_be_attached()
            assert '<!--' not in comments.first.inner_text()
            page.locator('details:has(#source-format) > summary').click()
            page.locator('#source-format').click()
            expect(page.locator('#spec .raw').filter(has_text='<!--').first).to_be_visible()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
