"""Focused headless check of workflow previews; optional screenshots via SAEL_UI_EVIDENCE_DIR."""
import os
from pathlib import Path
from browser_compare_scroll import local_server, sync_playwright


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            for scheme in ("light", "dark"):
                page = browser.new_page(viewport={"width": 1440, "height": 900}, color_scheme=scheme)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(url)
                page.locator("#spec .raw").first.wait_for()
                if scheme == "light":
                    page.locator("#theme").evaluate("button => button.click()")
                    assert page.locator("body").evaluate("body => body.classList.contains('light')")
                page.locator("#workflow-navigator-open").click()
                dialog = page.locator("dialog[open]:has([data-workflow])")
                try:
                    dialog.wait_for(timeout=10000)
                except Exception as exc:
                    raise AssertionError(f"workflow dialog unavailable: {page.locator('#notice').inner_text()} {errors}") from exc
                dialog.locator("[data-workflow]").select_option("all")
                dialog.locator("[data-scenario]").select_option("3")
                assert "未定義" in dialog.locator("[data-description]").inner_text()
                assert "終了条件" in dialog.locator("[data-description]").inner_text()
                dialog.locator("summary").filter(has_text="工程・受入義務の対応（候補）").click()
                dialog.locator("summary").filter(has_text="異常・分岐").first.click()
                anchor = dialog.locator("[data-description] small").filter(has_text="gui-work-scenarios.json#/scenarios/2/exceptions/").first
                anchor.wait_for(state="visible", timeout=5000)
                if os.environ.get("SAEL_UI_EVIDENCE_DIR"):
                    dest = Path(os.environ["SAEL_UI_EVIDENCE_DIR"])
                    dest.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(dest / f"workflow-{scheme}.png"))
                dialog.locator("[data-activate]").click()
                page.locator("#active-task-context").wait_for(state="visible")
                tool = page.get_by_role("dialog", name="決定表の候補評価")
                tool.wait_for(state="visible", timeout=15000)
                tool.locator("[data-close]").click()
                assert "REQ-" in page.locator("#active-task-context [aria-label='現在の対象と版']").inner_text()
                if scheme == "light":
                    task = page.locator("#active-task-context")
                    task.locator('[data-save]:enabled').wait_for()
                    task.locator('[data-note]').fill('対象別の下書き')
                    original = page.locator('#jump').input_value()
                    other = page.locator('#jump option').evaluate_all(
                        '(options, current) => options.find(o => o.value && o.value !== current)?.value', original)
                    assert other
                    page.locator('#jump').select_option(other)
                    task.get_by_text('対象が変わりました。', exact=False).wait_for()
                    assert task.locator('[data-save]').is_disabled()
                    page.locator('#jump').select_option(original)
                    task.locator('[data-save]:enabled').wait_for()
                    assert task.locator('[data-note]').input_value() == '対象別の下書き'
                if os.environ.get("SAEL_UI_EVIDENCE_DIR"):
                    page.screenshot(path=str(Path(os.environ["SAEL_UI_EVIDENCE_DIR"]) / f"active-{scheme}.png"))
                page.close()
        finally:
            browser.close()
    print("Workflow preview browser: PASS")


if __name__ == "__main__":
    main()
