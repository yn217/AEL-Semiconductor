"""Exercise the RTL comparison picker with deferred verification links."""
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server(deferred=True) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 2560, 'height': 1440})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            page.locator('#compare-preset').select_option('spec-rtl')
            page.locator('details').filter(has=page.locator('#compare-pattern-toggle')).last.evaluate(
                'e => e.open = true')
            page.locator('#compare-pattern-toggle').click()
            compare = page.locator('#compare-patterns')
            compare.get_by_role('combobox', name='併記する検証パタン').select_option('VP-FIFO-003-03')
            compare.locator('[data-compare-cp="CP-01"]').click()
            nav = compare.locator('[data-section="compare-sva"]')
            picker = compare.get_by_role('combobox', name='対応SVAの範囲')
            picker.wait_for()
            assert picker.locator('option').count() <= 20
            assert int(nav.locator('small').inner_text().split('/')[-1].strip()) > 1024
            failures = []

            def fail_once(route):
                if 'start=20' in route.request.url and not failures:
                    failures.append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            page.route('**/pattern-field/**', fail_once)
            nav.get_by_role('button', name='次へ').click()
            compare.get_by_role('button', name='再試行').click(timeout=5000)
            assert failures, 'The second page must be fetched on demand'
            picker.wait_for()
            picker.select_option(index=1)
            nav.get_by_text('21–40 /', exact=False).wait_for()
            nav.get_by_role('button', name='前へ').click()
            nav.get_by_text('1–20 /', exact=False).wait_for()
        finally:
            browser.close()
    print('Deferred comparison SVA paging: PASS')


if __name__ == '__main__':
    main()
