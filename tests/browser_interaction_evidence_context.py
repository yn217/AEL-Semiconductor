"""Verify an actual interaction source jump carries its verified context."""
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            page.goto(url)
            page.evaluate("""() => window.addEventListener('sael:source-jump',
                e => {window.lastInteractionContext=e.detail.sourceContext})""")
            page.locator("details:has(#interaction-preview-open) > summary").click()
            page.locator("#interaction-preview-open").click()
            dialog = page.get_by_role("dialog", name="動作組合せ候補")
            dialog.locator("[data-kind=before]").click()
            dialog.locator("[data-left=READ][data-right=WRITE]").click()
            dialog.get_by_role("button", name="OPC-FIFO-02", exact=False).first.click()
            cells = dialog.locator("[data-expectation]")
            expect(cells.first).to_be_visible(timeout=30000)
            source = dialog.locator("[data-detail] details[data-source-anchor]")
            for cell in cells.all():
                cell.click()
                if source.count():
                    break
            expect(source.first).to_be_attached()
            selected_id = dialog.locator("[data-expectation][aria-pressed=true]").first.get_attribute("data-expectation")
            source.first.locator("summary").click()
            source.first.get_by_role("button", name="原文へ移動").click()
            expect(dialog).to_be_hidden()
            context = page.evaluate("window.lastInteractionContext")
            assert context and context["projectId"] and context["snapshotId"] and context["profileId"], context
            page.get_by_role("button", name="動作組合の観測点へ戻る").click()
            expect(dialog).to_be_visible()
            expect(dialog.locator("[data-expectation][aria-pressed=true]").first).to_be_visible()
            assert dialog.locator("[data-expectation][aria-pressed=true]").first.get_attribute("data-expectation") == selected_id
        finally:
            browser.close()


if __name__ == "__main__":
    main()
