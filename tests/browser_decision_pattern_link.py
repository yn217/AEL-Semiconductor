"""Open an explicitly linked verification pattern from a decision cell."""
import re
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            def open_target():
                menu = page.locator("details:has(#decision-preview-open)")
                if not menu.evaluate("e => e.open"):
                    menu.locator("summary").click()
                page.locator("#decision-preview-open").click()
                dialog = page.get_by_role("dialog", name="決定表の候補評価")
                cells = dialog.locator("button[data-output-id=wr_accept]")
                expect(cells.first).to_be_visible(timeout=30000)
                target = dialog.get_by_role("button", name=re.compile("VP-FIFO-003-03.*検証パタンへ"))
                for i in range(min(cells.count(), 20)):
                    cells.nth(i).click()
                    if target.count():
                        break
                expect(target).to_be_visible()
                expect(target).to_contain_text("候補")
                return dialog, target
            dialog, target = open_target()
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path(os.environ["SAEL_UI_EVIDENCE"])
                out.mkdir(parents=True, exist_ok=True)
                target.scroll_into_view_if_needed()
                page.screenshot(path=str(out / "dark.png"))
                dialog.locator("[data-close]").click()
                theme = page.locator("#theme")
                menu = page.locator("details").filter(has=theme).last
                menu.evaluate("e => e.open = true")
                theme.click()
                dialog, target = open_target()
                target.scroll_into_view_if_needed()
                page.screenshot(path=str(out / "light.png"))
            selected = dialog.locator('td[aria-selected="true"] button[data-output-id]').first
            case_id = selected.locator("xpath=ancestor::tr").get_attribute("data-case-id")
            output_id = selected.get_attribute("data-output-id")
            target.click()
            expect(dialog).to_be_hidden()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-007", timeout=30000)
            expect(page.locator("#right-kind")).to_have_value("pattern", timeout=30000)
            expect(page.locator("#selection-context")).to_contain_text(case_id)
            menu = page.locator("details:has(#decision-preview-open)")
            if not menu.evaluate("e => e.open"):
                menu.locator("summary").click()
            page.locator("#decision-preview-open").click()
            expect(dialog).to_be_visible()
            restored = dialog.locator(f'tr[data-case-id="{case_id}"] td[aria-selected="true"] button[data-output-id="{output_id}"]')
            expect(restored).to_be_attached(timeout=30000)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
