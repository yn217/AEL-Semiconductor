"""Check comparison mode state and source position across tab switches."""
from browser_compare_scroll import local_server, sync_playwright


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 650})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-002')
            page.locator('#rtl .row').first.wait_for()
            position = page.locator('#rtl').evaluate("""e => {
              e.scrollTop=Math.min(100,e.scrollHeight-e.clientHeight); return e.scrollTop
            }""")
            assert position > 0
            page.locator('#mode-verification').click()
            page.locator('#right-kind').select_option('sva')
            page.locator('#verification .row').first.wait_for()
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            page.locator('#mode-spec').click()
            assert page.locator('#jump').input_value() == 'REQ-FIFO-002'
            page.locator('#rtl .row').first.wait_for()
            page.wait_for_function("""expected => Math.abs(document.querySelector('#rtl').scrollTop-expected)<3""",
                                   arg=position)
            page.locator('#mode-verification').click()
            assert page.locator('#right-kind').input_value() == 'sva'
            assert page.locator('#jump').input_value() == 'REQ-FIFO-003-A'
            assert not errors, errors
            print('Mode comparison restoration: PASS')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
