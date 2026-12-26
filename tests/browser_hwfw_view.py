"""Focused browser check for HW/FW declaration comparison."""
from browser_compare_scroll import local_server
from playwright.sync_api import expect, sync_playwright


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.locator("#hwfw-consistency-open").wait_for(state="attached")
            page.locator("details.command-menu").filter(has_text="ツール").locator("summary").click()
            page.locator("#hwfw-consistency-open").click()
            dialog = page.locator("#hwfw-consistency-view")
            expect(dialog.locator("[data-rows]")).to_contain_text("match_scoped")
            dialog.locator("[data-scenario]").select_option("mismatch")
            expect(dialog.locator("[data-rows]")).to_contain_text("diff_candidate")
            dialog.locator("[data-scenario]").select_option("unknown")
            expect(dialog.locator("[data-rows]")).to_contain_text("unknown")
            dialog.locator("[data-scenario]").select_option("rmw")
            expect(dialog.locator("[data-rows]")).to_contain_text("B")
            dialog.locator("[data-close]").click()
            expect(dialog).not_to_be_visible()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
    print("HW/FW comparison workbench: PASS")
