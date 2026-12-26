"""Focused browser check for engineering workspace navigation."""
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.locator("#jump option[value='REQ-FIFO-002']").wait_for(state="attached")
            page.locator("#jump").select_option("REQ-FIFO-002")
            page.get_by_role("button", name="工程別ツール").click()
            dialog = page.locator("dialog[open][aria-label='工程別ツール']")
            dialog.wait_for(timeout=8000)
            dialog.get_by_role("combobox").select_option("GUI-015")
            assert "REQ-FIFO-002" in dialog.get_by_role("status").inner_text()
            dialog.get_by_role("button", name="実行証跡").click()
            assert page.locator("#right-kind").input_value() == "evidence"
        finally:
            browser.close()


if __name__ == "__main__":
    main()
