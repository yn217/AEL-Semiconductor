"""Check diagram selection without replacing SVG geometry in the workbench."""
import argparse
from playwright.sync_api import sync_playwright


def check(url, channel):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
        try:
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            page.goto(url, wait_until="domcontentloaded", timeout=120000)
            page.locator("#spec .raw, #spec .row").first.wait_for(timeout=30000)
            page.locator("details").filter(has=page.locator("#evidence-commands")).last.evaluate(
                "element => element.open = true")
            page.locator("#evidence-commands").get_by_role("button", name="回路図", exact=True).click()
            panel = page.locator(".diagram-panel[open]")
            element = panel.locator('[data-diagram-id="write_gate"]')
            element.wait_for(timeout=30000)
            panel.evaluate("p => {p.savedSvg = p.querySelector('[data-canvas] svg');"
                           "p.savedElements = [...p.savedSvg.querySelectorAll('[data-diagram-id]')]} ")
            element.focus()
            element.press("Enter")
            panel.locator('[data-details] button').first.wait_for(timeout=30000)
            assert element.evaluate("e => e.classList.contains('diagram-selected')")
            panel.locator('[data-highlight]').click()
            page.wait_for_function("""() => {
              const p = document.querySelector('.diagram-panel');
              return !p.querySelector('[data-diagram-id=write_gate]').classList.contains('diagram-selected');
            }""", timeout=30000)
            assert panel.evaluate("p => p.savedSvg === p.querySelector('[data-canvas] svg') && "
                                  "p.savedElements.every(e => e.isConnected)")
            # A linked element outside a zoomed view is revealed at the
            # existing scale when the requirement is highlighted.
            for _ in range(5):
                panel.locator('[data-in]').click()
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            panel.locator('[data-highlight]').click()
            page.wait_for_function("""() => document.querySelector(
              '.diagram-panel [data-diagram-id=write_gate]')?.classList.contains('diagram-match')""",
                                   timeout=30000)
            assert element.evaluate("""e => {
              const b=e.getBBox(), v=e.ownerSVGElement.viewBox.baseVal;
              return b.x >= v.x-0.01 && b.y >= v.y-0.01 &&
                b.x+b.width <= v.x+v.width+0.01 && b.y+b.height <= v.y+v.height+0.01;
            }""")
            assert panel.evaluate("p => p.savedSvg === p.querySelector('[data-canvas] svg')")
            panel.locator('[data-close]').click()
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--channel")
    args = parser.parse_args()
    check(args.url, args.channel)
    print("Diagram geometry retention: PASS")
