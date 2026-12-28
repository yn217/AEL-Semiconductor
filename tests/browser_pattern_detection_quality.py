"""Exercise the plan quality projection in the local Workbench."""
from pathlib import Path

from browser_pattern_sections import fixture_server, sync_playwright


def main():
    output = Path("docs/screenshots/verification-plan")
    output.mkdir(parents=True, exist_ok=True)
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state="attached")
            button = page.get_by_role("button", name="検証計画", exact=True)
            page.locator("summary").get_by_text("検証設計", exact=True).click()
            button.click()
            dialog = page.locator("dialog.verification-plan[open]")
            status = dialog.locator('[role="status"]')
            status.get_by_text("承認パタン義務参照", exact=False).wait_for()
            page.screenshot(path=str(output / "dark.png"))
            dialog.locator("[data-close]").click()
            page.locator("summary").get_by_text("表示", exact=True).click()
            page.locator("#theme").click()
            page.locator("summary").get_by_text("検証設計", exact=True).click()
            button.click()
            status.get_by_text("承認パタン義務参照", exact=False).wait_for()
            page.screenshot(path=str(output / "light.png"))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
