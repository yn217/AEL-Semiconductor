"""Verify SVA text selections can inspect their related anchors."""
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.set_default_timeout(12000)
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            page.locator('#right-kind').select_option('sva')
            row = page.locator('#verification .row').filter(has_text='property').first
            row.wait_for()
            row.evaluate("""row => {
              const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT)
              let node
              while(node=walker.nextNode()){
                if(node.parentElement.closest('.num')||node.textContent.trim().length<2)continue
                const range=document.createRange()
                range.setStart(node,0);range.setEnd(node,Math.min(4,node.length))
                const selection=window.getSelection()
                selection.removeAllRanges();selection.addRange(range);return
              }
              throw Error('No code text')
            }""")
            page.get_by_role('button', name='選択範囲の関連').click()
            dialog = page.get_by_role('dialog', name='選択範囲の関連')
            dialog.get_by_text('選択範囲の関連 ·', exact=False).wait_for()
            assert 'RTL範囲を指定' not in dialog.inner_text()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
