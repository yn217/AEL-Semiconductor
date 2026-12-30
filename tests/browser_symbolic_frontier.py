"""Check the symbolic frontier controls in the planner dialog."""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            page.goto(url)
            button = page.locator('#ai-planner-open')
            button.evaluate('e => e.click()')
            section = page.get_by_text('条件組合せ探索', exact=True)
            section.wait_for()
            section.click()
            resume = page.locator('[data-comb-resume]')
            expect(resume).to_be_disabled()
            resume.scroll_into_view_if_needed()
            if args.out:
                page.screenshot(path=str(args.out / 'dark.png'))
                page.evaluate("() => document.querySelector('dialog[open]')?.close()")
                page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open=true')
                page.locator('#theme').click()
                button.evaluate('e => e.click()')
                section.wait_for()
                if not resume.is_visible():
                    section.click()
                resume.scroll_into_view_if_needed()
                page.screenshot(path=str(args.out / 'light.png'))
        finally:
            browser.close()


if __name__ == '__main__':
    main()
