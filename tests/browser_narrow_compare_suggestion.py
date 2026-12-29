"""Narrow comparison offers an explicit layout change without changing selection."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 620, 'height': 900})
            page.goto(url, wait_until='domcontentloaded')
            hint = page.locator('#compact-layout-hint')
            workspace = page.locator('#workspace')
            expect(hint).to_be_visible()
            assert not workspace.evaluate("el => el.classList.contains('stacked')")
            selected = page.locator('#jump').input_value()
            hint.click()
            expect(workspace).to_have_class(__import__('re').compile(r'\bstacked\b'))
            expect(hint).to_be_hidden()
            expect(workspace).to_have_attribute('data-mobile-split', 'true')
            assert page.locator('#jump').input_value() == selected
            if output := os.environ.get('SAEL_UI_EVIDENCE'):
                directory = Path(output)
                directory.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(directory / 'dark.png'))
                page.locator('body').evaluate("body => body.classList.add('light')")
                page.screenshot(path=str(directory / 'light.png'))
        finally:
            browser.close()


if __name__ == '__main__':
    main()
