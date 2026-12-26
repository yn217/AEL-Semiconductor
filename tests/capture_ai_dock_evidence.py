"""Capture the AI dock with a fixed local fixture in both themes."""
from browser_pattern_sections import fixture_server, sync_playwright
from browser_ai_dock_layout import EMIT


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.goto(url)
            page.wait_for_function("() => document.querySelector('#jump')?.value")
            page.locator('#ai-dock-toggle').click()
            page.locator('#ai-review-dock [data-ai-right]').click()
            page.wait_for_function("() => document.querySelector('#ai-review-dock').dataset.placement === 'right'")
            page.evaluate(EMIT)
            page.locator('[data-freshness="stale"]').wait_for()
            page.screenshot(path='docs/ui-evidence/ai-dock-dark.png')
            page.locator('details').filter(has=page.locator('#theme')).first.locator('summary').click()
            page.locator('#theme').click()
            page.screenshot(path='docs/ui-evidence/ai-dock-light.png')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
