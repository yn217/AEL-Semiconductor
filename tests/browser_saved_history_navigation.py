"""Verify saved-history navigation in the FIFO workbench."""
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
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.goto(url)
            jump = page.locator('#jump')
            jump.locator('option[value="REQ-FIFO-002"]').wait_for(state='attached')
            jump.select_option('REQ-FIFO-002')
            jump.select_option('REQ-FIFO-003')
            page.wait_for_function("""() => Object.values(sessionStorage).some(v=>{
              try{return JSON.parse(v).history?.includes('REQ-FIFO-002')}catch{return false}
            })""", timeout=30000)
            page.reload()
            page.get_by_text('保存した履歴', exact=True).click()
            page.get_by_role('button', name='REQ-FIFO-002', exact=True).click()
            expect(jump).to_have_value('REQ-FIFO-002')
            if args.out:
                page.screenshot(path=str(args.out / 'history-dark.png'))
                page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open = true')
                page.locator('#theme').click()
                page.screenshot(path=str(args.out / 'history-light.png'))
        finally:
            browser.close()


if __name__ == '__main__':
    main()
