"""Focused source selection to trace proposal check."""
from pathlib import Path
import os
from threading import Thread
import sys
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

if __name__ == "__main__":
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                row = page.locator('#spec .raw[data-line="39"]')
                expect(row).to_be_attached()
                for raw in (False, True):
                    if raw:
                        page.locator('details:has(#source-format) > summary').click()
                        page.locator('#source-format').click()
                    row.evaluate("""row => {
                      const walker = document.createTreeWalker(row, NodeFilter.SHOW_TEXT);
                      let node;
                      while ((node = walker.nextNode())) {
                        if (!row.firstChild.contains(node) && node.textContent.trim().length > 3) break;
                      }
                      if (!node) throw Error('No source text');
                      const range = document.createRange();
                      range.setStart(node, 0);
                      range.setEnd(node, 3);
                      const selection = window.getSelection();
                      selection.removeAllRanges();
                      selection.addRange(range);
                    }""")
                    page.locator('#review-open').click()
                    expect(page.locator('#review-source-context')).to_contain_text('仕様原文 ART-SPEC')
                    expect(page.locator('#review-fields')).to_be_visible()
                    expect(page.locator('#review-relation')).to_have_value('implemented_by')
                    page.locator('#review-to').select_option('ART-RTL')
                    page.locator('#review-spans').fill('26:3-26:46')
                    page.locator('#review-preview-button').click()
                    expect(page.locator('#review-preview')).to_contain_text('新規アンカー')
                    page.locator('#review-close').click()
                page.locator('details:has(#source-format) > summary').click()
                page.locator('#source-format').click()
                cell=page.locator('#spec [data-cell-start]').first
                cell.click()
                if os.environ.get('SAEL_UI_EVIDENCE'):
                    output=Path(os.environ['SAEL_UI_EVIDENCE'])
                    output.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(output/'selected-cell-dark.png'))
                    def toggle_theme():
                        menu=page.locator('details:has(#theme)')
                        if not menu.evaluate('el => el.open'):
                            menu.locator('summary').click()
                        page.locator('#theme').click()
                        if menu.evaluate('el => el.open'):
                            menu.locator('summary').click()
                        cell.click()
                    toggle_theme()
                    page.screenshot(path=str(output/'selected-cell-light.png'))
                    toggle_theme()
                page.locator('#review-open').click()
                expect(page.locator('#review-source-context')).to_contain_text('仕様原文 ART-SPEC')
                page.locator('#review-close').click()
                cell.click()
                menu=page.locator('details:has(#manual-requirement)')
                if not menu.evaluate('el => el.open'):
                    menu.locator('summary').click()
                page.locator('#manual-requirement').click()
                expect(page.locator('#manual-requirement-dialog')).to_be_visible()
                browser.close()
        finally:
            server.shutdown()
            thread.join()
