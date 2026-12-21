"""Targeted headless check of three-pane comparison at desktop size."""
from pathlib import Path
import os

from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state="attached")
            page.locator("#jump").select_option("REQ-FIFO-003-A")
            page.locator('#compare-preset').select_option('pattern-sva')
            page.locator('#three-pane').click()
            page.locator('#workspace.three-pane').wait_for()
            assert page.locator('#left-pattern').get_attribute('aria-pressed') == 'false'
            page.locator('#jump').select_option('REQ-FIFO-002')
            page.wait_for_function("() => new URLSearchParams(location.hash.slice(1)).get('req')==='REQ-FIFO-002'")
            page.go_back()
            page.locator('#workspace.three-pane').wait_for()
            assert page.locator('#jump').input_value() == 'REQ-FIFO-003-A'
            page.locator('#three-pane').click()
            assert page.locator('#left-pattern').get_attribute('aria-pressed') == 'true'
            page.locator('#compare-preset').select_option('spec-rtl')
            page.locator("#links button[data-id]").first.click()
            page.locator('#rtl [data-linked="1"] mark').first.wait_for()
            button = page.locator("#three-pane")
            assert button.is_enabled()
            button.click()
            page.locator('#workspace.three-pane').wait_for()
            page.wait_for_function("""() => {
              const section=document.querySelector('#workspace > section:nth-of-type(2)')
              return section.dataset.compareInline==='true' &&
                !document.querySelector('#compare-patterns').hidden
            }""")
            boxes = [page.locator(selector).bounding_box()
                     for selector in ("#spec", "#rtl", "#compare-patterns")]
            assert all(box and box["width"] >= minimum
                       for box, minimum in zip(boxes, (350, 250, 210))), boxes
            assert boxes[0]["x"] < boxes[1]["x"] < boxes[2]["x"], boxes
            assert abs(boxes[1]["y"] - boxes[2]["y"]) < 3, boxes
            sections = [page.locator(selector).bounding_box() for selector in
                        ("#workspace > section:first-child", "#workspace > section:nth-of-type(2)")]
            assert abs(sections[0]["y"] - sections[1]["y"]) < 3, sections
            page.wait_for_function("() => new URLSearchParams(location.hash.slice(1)).get('three')==='1'")
            shared = browser.new_page(viewport={"width": 1920, "height": 1080})
            try:
                shared.goto(page.url)
                shared.locator('#workspace.three-pane').wait_for()
                assert shared.locator('#jump').input_value() == 'REQ-FIFO-003-A'
            finally:
                shared.close()
            output = os.environ.get("SAEL_UI_EVIDENCE")
            if output:
                folder = Path(output)
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(folder / "three-pane-1920-dark.png"))
                page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open=true")
                page.locator("#theme").click()
                page.screenshot(path=str(folder / "three-pane-1920-light.png"))
            button.click()
            page.go_back()
            page.locator('#workspace.three-pane').wait_for()
            page.set_viewport_size({"width": 1000, "height": 800})
            page.wait_for_function("() => document.querySelector('#three-pane').disabled")
            assert button.get_attribute("aria-pressed") == "false"
            assert not errors, errors
            print("Three-pane desktop and resize: PASS")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
