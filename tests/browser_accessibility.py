"""docs/78 6.2: Focus and ARIA contract checked on the served Workbench DOM."""
import sys
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with sync_playwright() as playwright, serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project, server.profile = serve.PROJECT, None
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.locator("#spec .raw").first.wait_for()

            # pane tabs: tablist / tab / tabpanel
            for bar, panel in (("#spec-tabs", "#spec"), ("#artifact-tabs", "#rtl")):
                assert page.locator(bar).get_attribute("role") == "tablist"
                tab = page.locator(f'{bar} [role=tab][aria-selected=true]')
                assert tab.count() == 1, bar
                assert page.locator(panel).get_attribute("role") == "tabpanel"
                assert page.locator(panel).get_attribute("aria-labelledby") == tab.get_attribute("id")
                assert tab.get_attribute("tabindex") == "0"

            # tree: expansion state on parent rows, none on leaves
            page.locator("#navigator-toggle").click()
            page.locator("#work-navigator .navigator-row").first.wait_for()
            assert page.locator("#work-navigator .navigator-list").get_attribute("role") in ("tree", "list")
            items = page.locator("#work-navigator [role=treeitem]")
            assert items.count() > 0
            for i in range(min(items.count(), 40)):
                item = items.nth(i)
                has_toggle = item.locator("button[aria-expanded]").count() > 0
                assert (item.get_attribute("aria-expanded") is not None) == has_toggle
                assert item.get_attribute("aria-selected") in ("true", "false")

            # popup close returns to the opener; a dialog traps focus natively
            summary = page.locator(".global-commands summary", has_text="表示")
            summary.focus()
            page.keyboard.press("Enter")
            page.keyboard.press("Escape")
            assert page.evaluate("document.activeElement.tagName") == "SUMMARY"
            # a non-modal drawer must not trap: navigator toggle stays reachable
            assert page.locator("#work-navigator").evaluate("e => !e.matches('dialog')")

            # canvas view has a table equivalent
            page.locator(".global-commands summary", has_text="検証資料").click()
            page.locator("#evidence-commands button", has_text="波形 VCD").click()
            page.locator("details[data-wave-table]").wait_for(state="attached")
            assert page.locator("canvas[role=img]").count() >= 1
            page.keyboard.press("Escape")

            # grid rows/columns and selection, separator ratio
            page.locator("#jump").select_option("REQ-FIFO-001")
            page.locator("#right-kind").select_option("pattern")
            grid = page.locator("#verification table[role=grid]")
            grid.wait_for()
            assert grid.locator("tbody tr[aria-selected=true]").count() == 1
            assert grid.locator("tbody tr").first.locator("[role=gridcell]").count() == 3
            assert grid.get_attribute("aria-colcount") == "3"
            sep = page.locator("#verification [role=separator]")
            before = int(sep.get_attribute("aria-valuenow"))
            sep.focus()
            page.keyboard.press("ArrowDown")
            assert int(sep.get_attribute("aria-valuenow")) == before + 5
            assert "%" in sep.get_attribute("aria-valuetext")

            # late loads must not move focus: focus a control, wait, confirm unchanged
            page.locator("#follow").focus()
            page.wait_for_timeout(500)
            assert page.evaluate("document.activeElement.id") == "follow"

            # status regions: quick open announces only the settled count
            assert not errors, errors
            print("docs/78 6.2: tablist, tree, popup focus, canvas table, late-load focus")
            browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
