"""Check the offscreen count controls against a windowed trace response."""
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            page.evaluate("""window.dispatchEvent(new CustomEvent('sael:trace-edges',{detail:{rtl:true,
              edges:{groups:[],offscreen:{above:0,below:7,state:'approved',belowTarget:{artifact:'ART-RTL',
                span:{startLine:27,startColumn:1,endLine:27,endColumn:2},owner:'REQ-FIFO-003-A'},
                states:{stale:{above:2,below:0,aboveTarget:{artifact:'ART-RTL',
                  span:{startLine:1,startColumn:1,endLine:1,endColumn:2},owner:'REQ-FIFO-003-A'}}}}}}}))""")
            button = page.locator('.trace-direction-controls button').nth(1)
            expect(button).to_contain_text('7', timeout=15000)
            page.locator('.trace-direction-controls details summary').click()
            stale = page.locator('.trace-direction-controls button[title^="失効"]').first
            expect(stale).to_contain_text('2')
            page.evaluate("window.directionJump=null;window.addEventListener('sael:source-jump',e=>window.directionJump=e.detail,{once:true})")
            stale.click()
            assert page.evaluate('!!window.directionJump?.artifact')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
