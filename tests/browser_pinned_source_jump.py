"""An explicit source jump must obtain consent before replacing a pinned RTL pane."""
import argparse
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-002')
            page.locator('#pin').click()
            expect(page.locator('#pin')).to_have_class(re.compile('on'))
            if args.out:
                args.out.mkdir(parents=True, exist_ok=True)
                page.locator('#jump').select_option('REQ-FIFO-003-A')
                expect(page.locator('#fixed')).to_be_visible()
                page.screenshot(path=str(args.out / 'selection-pin-dark.png'))
                page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open = true')
                page.locator('#theme').click()
                page.screenshot(path=str(args.out / 'selection-pin-light.png'))
            page.locator('#aux-toggle').evaluate('e => e.click()')

            def open_source():
                page.locator('#sva-structure').evaluate('e => e.click()')
                dialog = page.get_by_role('dialog', name='SVA 構造')
                dialog.locator('[data-file]').select_option('ART-SVA')
                dialog.get_by_role('button', name='原文へ').first.click()

            seen = []
            def dismiss(dialog):
                seen.append(dialog.message)
                dialog.dismiss()
            page.once('dialog', dismiss)
            open_source()
            assert len(seen) == 1 and '固定' in seen[0]
            expect(page.locator('#pin')).to_have_class(re.compile('on'))
            expect(page.locator('#right-kind')).to_have_value('rtl')
            page.once('dialog', lambda dialog: dialog.accept())
            open_source()
            expect(page.locator('#right-kind')).to_have_value('sva')
            expect(page.locator('#verification [data-source-artifact="ART-SVA"]').first).to_be_attached()
            assert page.locator('#pin').is_hidden()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
