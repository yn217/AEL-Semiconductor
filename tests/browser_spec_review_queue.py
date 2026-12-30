"""Exercise the specification review queue against an isolated FIFO fixture."""
import os
from pathlib import Path
from browser_pattern_sections import fixture_server, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url)
            button = page.locator("button").filter(has_text="仕様レビュー")
            button.wait_for(state="attached", timeout=15000)
            menu = page.locator("details.command-menu").filter(has=button)
            if menu.count() and not menu.evaluate("(element) => element.open"):
                menu.locator("summary").click()
            button.click(timeout=15000)
            dialog = page.locator("dialog[open]").filter(has=page.locator("[data-save-next]"))
            dialog.locator("[data-obligation]").first.wait_for(timeout=15000)
            screenshot_dir = os.environ.get("SAEL_SCREENSHOT_DIR")
            if screenshot_dir:
                directory = Path(screenshot_dir)
                directory.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(directory / "spec-review-dark.png"))
                dialog.locator("[data-close]").click()
                theme = page.locator("#theme")
                theme_menu = page.locator("details.command-menu").filter(has=theme)
                if not theme_menu.evaluate("e => e.open"):
                    theme_menu.locator("summary").click()
                theme.click()
                if not menu.evaluate("e => e.open"):
                    menu.locator("summary").click()
                button.click()
                dialog.locator("[data-obligation]").first.wait_for(timeout=15000)
                page.screenshot(path=str(directory / "spec-review-light.png"))
            first = dialog.locator("[data-obligation][aria-current=true]").get_attribute("data-obligation")
            measurement = dialog.get_by_text("連続レビュー評価", exact=True)
            measurement.click()
            dialog.locator("[data-start]").click()
            assert "完了 0/100" in dialog.locator("details output").inner_text()
            if screenshot_dir:
                for theme in ("dark", "light"):
                    page.evaluate("(theme) => document.body.classList.toggle('light', theme === 'light')", theme)
                    page.screenshot(path=str(directory / ("review-measurement-" + theme + ".png")))
            dialog.locator("[data-stop]").click()
            assert dialog.locator("[data-export]").is_enabled()
            measurement.click()
            dialog.locator("[data-reason]").fill("retained across selection")
            dialog.locator("[data-next-unprocessed]").click()
            assert dialog.locator("[data-leave-prompt]").is_visible()
            if screenshot_dir:
                for theme in ("dark", "light"):
                    page.evaluate("(theme) => document.body.classList.toggle('light', theme === 'light')", theme)
                    page.screenshot(path=str(directory / ("review-transition-" + theme + ".png")))
            dialog.locator("[data-leave-cancel]").click()
            assert dialog.locator("[data-reason]").input_value() == "retained across selection"
            dialog.locator("[data-next-unprocessed]").click()
            dialog.locator("[data-leave-discard]").click()
            page.wait_for_function("""first =>
              document.querySelector('dialog[open] [data-obligation][aria-current=true]')?.dataset.obligation !== first
            """, arg=first, timeout=15000)
            dialog.locator('[data-obligation="' + first + '"]').click()
            assert dialog.locator("[data-reason]").input_value() != "retained across selection"
            dialog.locator("[data-reason]").fill("retained across selection")
            if screenshot_dir:
                for theme in ("dark", "light"):
                    page.evaluate("(theme) => document.body.classList.toggle('light', theme === 'light')", theme)
                    page.screenshot(path=str(directory / ("spec-review-draft-" + theme + ".png")))
            assert dialog.locator("[data-obligation][aria-current=true] [data-draft-badge]").count() == 1
            second = dialog.locator("[data-obligation]").nth(1)
            if second.get_attribute("data-obligation") != first:
                second.click()
                dialog.locator('[data-obligation="' + first + '"]').click()
                assert dialog.locator("[data-reason]").input_value() == "retained across selection"
            page.once("dialog", lambda prompt: prompt.accept())
            dialog.locator("[data-discard]").click()
            assert dialog.locator("[data-draft-badge]").count() == 0
            dialog.locator("[data-reason]").fill("FIFO source reviewed")
            dialog.locator("[data-keep]").click()
            dialog.locator("[data-reason]").fill("temporary edit")
            page.once("dialog", lambda prompt: prompt.accept())
            dialog.locator("[data-restore]").click()
            assert dialog.locator("[data-reason]").input_value() == "FIFO source reviewed"
            assert dialog.locator("[data-save-next]").is_disabled()
            dialog.locator("[data-reason]").press("Control+Shift+Enter")
            assert dialog.locator("[data-obligation][aria-current=true]").get_attribute("data-obligation") == first
            dialog.locator("[data-confirm]").check()
            dialog.locator("[data-reason]").press("Control+Shift+Enter")
            page.wait_for_function(
                "(first) => document.querySelector('dialog[open] [data-obligation][aria-current=true]')?.dataset.obligation !== first",
                arg=first, timeout=15000)
            assert "記録しました" in dialog.locator("[data-status]").inner_text()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
