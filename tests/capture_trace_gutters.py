"""Capture the actual comparison UI after selecting a FIFO requirement."""
import argparse
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path(__file__).resolve().parents[1] / 'docs/images/workbench')
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            for theme in ('dark', 'light'):
                page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
                if theme == 'light':
                    page.locator('header details').filter(has_text='表示').locator('summary').click()
                    page.locator('#theme').click()
                page.locator('#jump').select_option('REQ-FIFO-003-A')
                if page.locator('#follow').get_attribute('aria-pressed') != 'true':
                    page.locator('#follow').click()
                candidate = page.locator('#candidate-preview')
                if candidate.is_visible():
                    candidate.click()
                expect(page.locator('#rtl mark').first).to_be_visible(timeout=30000)
                expect(page.locator('.link-overlay path').first).to_have_attribute('d', __import__('re').compile('.+'))
                page.screenshot(path=str(out / f'trace-gutters-{theme}.png'))
                page.close()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
