"""Focused keyboard interaction acceptance for requirement/source trace navigation."""
import sys
from time import monotonic
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def wait_for_requirement(page, requirement_id):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if page.locator("#jump").input_value() == requirement_id:
            return
        page.wait_for_timeout(20)
    raise AssertionError((page.locator("#jump").input_value(), page.locator("#status").inner_text()))


def tab_to(page, selector, limit=250):
    """Reach a control through the browser's actual sequential focus order."""
    visited = []
    for _ in range(limit):
        page.keyboard.press("Tab")
        if len(visited) < 80:
            visited.append(page.evaluate("() => [document.activeElement.tagName, document.activeElement.id, document.activeElement.textContent.slice(0, 25)]"))
        if page.evaluate("selector => document.activeElement.matches(selector)", selector):
            assert page.locator(selector).is_visible(), selector
            assert page.evaluate("() => document.activeElement.matches(':focus-visible')"), selector
            return
    raise AssertionError(f"Not reachable by Tab: {selector}; focus order: {visited}")


class TestHTTPServer(serve.ThreadingHTTPServer):
    def __exit__(self, *args):
        self.shutdown()
        thread = getattr(self, "test_thread", None)
        if thread:
            thread.join()
        return super().__exit__(*args)


def main():
    with sync_playwright() as playwright, TestHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        server.test_thread = thread
        thread.start()
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.locator("#spec .raw").first.wait_for()

        tab_to(page, 'details:has(#source) > summary')
        page.keyboard.press("Enter")
        tab_to(page, '#source')
        page.keyboard.press("Enter")
        requirement = page.locator('#spec article[data-id="REQ-FIFO-003-B"]')
        tab_to(page, '#spec article[data-id="REQ-FIFO-003-B"]')
        assert requirement.get_attribute("role") == "button"
        page.keyboard.press("Space")
        wait_for_requirement(page, "REQ-FIFO-003-B")

        tab_to(page, '#follow')
        page.keyboard.press("Enter")
        tab_to(page, '#spec article[data-id="REQ-FIFO-003-A"]')
        page.keyboard.press("Space")
        wait_for_requirement(page, "REQ-FIFO-003-A")
        source_row = page.locator('#rtl .mapped[data-line="26"]')
        tab_to(page, '#rtl .mapped[data-line="26"]')
        assert source_row.get_attribute("role") == "button"
        page.keyboard.press("Enter")

        related = page.locator('#status [data-id="REQ-FIFO-005"]')
        related.wait_for()
        tab_to(page, '#status [data-id="REQ-FIFO-005"]')
        page.keyboard.press("Space")
        wait_for_requirement(page, "REQ-FIFO-005")
        tab_to(page, '#back')
        page.keyboard.press("Enter")
        wait_for_requirement(page, "REQ-FIFO-003-A")
        assert not errors, errors
        print("Keyboard Space/Enter: Spec → RTL → related requirement → history back")
        browser.close()


if __name__ == "__main__":
    main()
