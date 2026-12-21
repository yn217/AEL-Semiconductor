"""Check AI dock placement and responsive fallback in a browser."""
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator('#ai-dock-toggle').click()
            dock = page.locator('#ai-review-dock')
            right = dock.locator('[data-ai-right]')
            assert right.is_enabled()
            right.click()
            page.wait_for_function("() => document.querySelector('#ai-review-dock').dataset.placement === 'right'")
            workspace = page.locator('#workspace').bounding_box()
            panel = dock.bounding_box()
            assert panel['x'] >= workspace['x'] + workspace['width'] - 2, (workspace, panel)
            draft = dock.locator('textarea')
            draft.fill('確認事項')
            dock.get_by_role('button', name='最大化', exact=True).click()
            page.wait_for_function("() => document.querySelector('#ai-review-dock').classList.contains('maximized')")
            assert draft.input_value() == '確認事項'
            dock.get_by_role('button', name='元に戻す', exact=True).click()
            assert not dock.evaluate("el => el.classList.contains('maximized')")
            assert draft.input_value() == '確認事項'
            page.set_viewport_size({'width': 950, 'height': 800})
            page.wait_for_function("() => document.querySelector('#ai-review-dock').dataset.placement === 'bottom'")
            assert right.is_disabled()
            assert draft.input_value() == '確認事項'
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.wait_for_function("() => document.querySelector('#ai-review-dock').dataset.placement === 'right'")
            assert draft.input_value() == '確認事項'
            assert not errors, errors
            print('AI dock responsive placement: PASS')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
