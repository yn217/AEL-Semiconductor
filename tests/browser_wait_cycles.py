"""Focused browser check for the recorded wait-cycle view."""
from browser_compare_scroll import local_server
from playwright.sync_api import expect, sync_playwright


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator("#wait-cycles-open").wait_for(state="attached", timeout=10000)
            page.locator('details.command-menu').filter(has_text="ツール").locator("summary").click()
            page.locator("#wait-cycles-open").click()
            dialog = page.locator("#wait-cycles-view")
            expect(dialog.locator("[data-status]")).to_contain_text("cycle_candidate")
            expect(dialog.locator("[data-graph] svg")).to_be_visible()
            expect(dialog.locator("[data-findings]")).to_contain_text("W0")
            dialog.get_by_role("button", name="synthetic:T0-holds-R0").click()
            expect(dialog.locator("[data-status]")).to_contain_text("解決できません")
            dialog.locator("[data-scenario]").select_option("escape")
            expect(dialog.locator("[data-findings]")).to_contain_text("解除代替あり")
            dialog.locator("[data-scenario]").select_option("unknown")
            expect(dialog.locator("[data-status]")).to_contain_text("insufficient_premise")
            dialog.locator("[data-close]").click()
            expect(dialog).not_to_be_visible()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
    print("Wait-cycle workbench: PASS")
