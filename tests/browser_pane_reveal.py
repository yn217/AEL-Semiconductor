"""Verify explicit source navigation while automatic follow is disabled."""
from browser_compare_scroll import local_server, sync_playwright


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003"]').wait_for(state="attached")
            if not page.locator('#follow').is_visible():
                page.locator('#work-overflow summary').click()
            page.locator('#follow').click()
            assert page.locator('#follow').get_attribute('aria-pressed') == 'false'
            page.locator('#jump').select_option('REQ-FIFO-003')
            page.locator('[data-related-step="1"]').click()
            page.locator('#rtl mark').first.wait_for()
            assert page.locator('#follow').get_attribute('aria-pressed') == 'false'
            page.locator('#rtl').evaluate('e => { e.scrollTop = 120 }')
            top = page.locator('#rtl').evaluate('e => e.scrollTop')
            assert top > 0
            page.locator('#jump').select_option('REQ-FIFO-006')
            page.wait_for_function("document.querySelector('#status').textContent.startsWith('REQ-FIFO-006')")
            page.wait_for_timeout(250)
            assert page.locator('#rtl').evaluate('e => e.scrollTop') == top
            assert not errors, errors
        finally:
            browser.close()


if __name__ == '__main__':
    main()
