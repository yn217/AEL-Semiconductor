"""#16 / UI-010,011: a multiline source drag keeps the selection and lists all owners."""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from browser_compare_scroll import local_server


def edge(row, end=False):
    return row.evaluate("""(row, end) => {
      const walker = document.createTreeWalker(row, NodeFilter.SHOW_TEXT, {
        acceptNode: node => node.parentElement.closest('.num')
          ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT
      })
      const nodes = []
      while (walker.nextNode()) if (walker.currentNode.length) nodes.push(walker.currentNode)
      const node = end ? nodes.at(-1) : nodes[0]
      const range = document.createRange()
      range.setStart(node, end ? node.length - 1 : 0)
      range.setEnd(node, end ? node.length : 1)
      const rect = range.getBoundingClientRect()
      return {x: end ? rect.right : rect.left, y: (rect.top + rect.bottom) / 2}
    }""", end)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    if args.evidence:
        args.evidence.mkdir(parents=True, exist_ok=True)
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url)
            page.locator("#spec .raw").first.wait_for(state="attached", timeout=60000)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state="attached", timeout=60000)
            page.locator("#jump").select_option("REQ-FIFO-003-A")
            page.locator('#links button[data-id="ANC-RTL-WR-ACCEPT"]').click()
            first = page.locator('#rtl .row').filter(has_text="assign wr_accept")
            last = page.locator('#rtl .row').filter(has_text="assign rd_accept")
            first.scroll_into_view_if_needed()
            last.scroll_into_view_if_needed()
            a, b = edge(first), edge(last, True)
            page.mouse.move(a["x"], a["y"])
            page.mouse.down()
            page.mouse.move(b["x"], b["y"], steps=12)
            page.mouse.up()
            expect(page.locator('#status button[data-id="REQ-FIFO-003-A"]')).to_be_attached()
            expect(page.locator('#status button[data-id="REQ-FIFO-002"]')).to_be_attached()
            assert page.evaluate("() => !window.getSelection().isCollapsed")
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-003-A")
            if args.evidence:
                page.screenshot(path=str(args.evidence / "drag-dark.png"))
                page.get_by_text("表示", exact=True).click()
                page.get_by_role("button", name="☼ ライト").click()
                page.screenshot(path=str(args.evidence / "drag-light.png"))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
