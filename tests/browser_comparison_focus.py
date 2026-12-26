"""Check the live requirement-to-RTL comparison focus."""
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.locator("#jump option[value='REQ-FIFO-002']").wait_for(state="attached")
            page.locator("#jump").select_option("REQ-FIFO-002")
            page.get_by_role("button", name="比較根拠").click()
            dialog = page.locator("dialog[open][aria-label='比較対象と判断根拠']")
            dialog.wait_for(timeout=10000)
            dialog.locator("[data-reveal]:enabled").wait_for(timeout=10000)
            dialog.locator("[data-reveal]").click()
            assert page.locator("#right-kind").input_value() == "rtl"
        finally:
            browser.close()


if __name__ == "__main__":
    main()
