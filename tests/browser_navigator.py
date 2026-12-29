"""Exercise lazy navigator construction and search in the workbench."""
from browser_compare_scroll import local_server, sync_playwright
from pathlib import Path
import sys
from unittest.mock import patch


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import serve
    # Exercise the compact catalog that large projects use.
    with patch.object(serve, "EAGER_LIMIT", 0), local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            wire = page.evaluate("async () => await (await fetch('/api/snapshot')).json()")
            assert wire["windowed"] and wire["lazyAnchors"]
            assert not any(row["kind"] == "Anchor" for row in wire["records"])
            page.locator("#spec .raw").first.wait_for()
            page.locator("#navigator-toggle").click()
            panel = page.locator("#work-navigator")
            panel.locator('[data-tab="spec"]').click()
            panel.locator('input[type="search"]').fill("REQ-FIFO-002")
            item = panel.locator(".navigator-item").filter(has_text="REQ-FIFO-002").first
            item.wait_for()
            assert item.locator(".navigator-id").inner_text() == "REQ-FIFO-002"
            assert item.get_attribute("title").startswith("REQ-FIFO-002")
            evidence = Path(__file__).resolve().parents[1] / "evidence/browser/navigator-identities"
            evidence.mkdir(parents=True, exist_ok=True)
            panel.screenshot(path=str(evidence / "dark.png"))
            theme_menu = page.locator("details:has(#theme)")
            if not theme_menu.evaluate("el => el.open"):
                theme_menu.locator("summary").first.click()
            page.locator("#theme").click()
            if theme_menu.evaluate("el => el.open"):
                theme_menu.locator("summary").first.click()
            panel.screenshot(path=str(evidence / "light.png"))
            row = item.locator("..")
            row.focus()
            page.keyboard.press("b")
            row.locator('[data-nav-action="bookmark"][aria-pressed="true"]').wait_for()
            row.focus()
            page.keyboard.press("Enter")
            assert page.locator("#jump").input_value() == "REQ-FIFO-002"
            panel.locator('[data-tab="files"]').click()
            panel.locator('input[type="search"]').fill("sync_fifo.sv")
            panel.locator(".navigator-item").filter(has_text="sync_fifo.sv").first.wait_for()
            page.locator("#jump").select_option("REQ-FIFO-002")
            mapped = page.locator("#rtl .mapped").first
            mapped.wait_for()
            mapped.click()
            page.locator("#spec .raw.selected").first.wait_for()
            assert not errors, errors
        finally:
            browser.close()
    print("Navigator browser: PASS")


if __name__ == "__main__":
    main()
