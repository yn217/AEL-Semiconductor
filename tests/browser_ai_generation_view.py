"""Targeted browser smoke test for the requirement-scoped generation view."""
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.locator("#jump option[value='REQ-FIFO-002']").wait_for(state="attached")
            page.locator("#jump").select_option("REQ-FIFO-002")
            page.locator("#ai-generation-toggle").evaluate("(b)=>b.click()")
            rows = page.locator("dialog[open] [data-generation-root] tr[data-key]")
            rows.first.wait_for(timeout=15000)
            assert rows.count() > 0
            rows.first.click()
            assert page.locator("dialog[open] [data-zone=spec] button[data-anchor]").count() > 0
        finally:
            browser.close()


if __name__ == "__main__":
    main()
