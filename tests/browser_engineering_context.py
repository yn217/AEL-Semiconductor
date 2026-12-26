"""Focused check of the live requirement context and source excerpt."""
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.locator("#jump option[value='REQ-FIFO-002']").wait_for(state="attached")
            page.locator("#jump").select_option("REQ-FIFO-002")
            page.get_by_role("button", name="作業対象と根拠").click()
            dock = page.locator("dialog[open] .engineering-context")
            dock.wait_for(timeout=10000)
            assert "REQ-FIFO-002" in dock.locator("[data-owner]").inner_text()
            dock.locator("[data-excerpt]").filter(has_text="").wait_for()
            page.wait_for_function("""() => {
                const el=document.querySelector('dialog[open] [data-excerpt]');
                return el && el.textContent && !el.textContent.includes('取得中');
            }""", timeout=10000)
            assert "取得できません" not in dock.locator("[data-excerpt]").inner_text()
            dock.locator("[data-pin]").click()
            assert "固定中" in dock.locator("[data-owner]").inner_text()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
