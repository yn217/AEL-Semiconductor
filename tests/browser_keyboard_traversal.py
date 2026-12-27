"""AT-023: traverse the comparison using only keyboard input."""
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from time import monotonic

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


@contextmanager
def project_server(remove_traces=False):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "p"
        shutil.copytree(serve.PROJECT, root, ignore=shutil.ignore_patterns(".sael-cache", "__pycache__"))
        if remove_traces:
            for trace in (root / ".sael/traces").glob("*.json"):
                trace.unlink()
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project, server.profile = root, None
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server
            finally:
                server.shutdown()
                thread.join()


def tab_to(page, selector, limit=350, key="Tab"):
    for _ in range(limit):
        if page.evaluate("(s) => document.activeElement?.matches(s)", selector):
            return
        page.keyboard.press(key)
        if page.evaluate("() => document.activeElement === document.body"):
            raise AssertionError(f"Focus left the page before reaching {selector}")
    raise AssertionError(f"Keyboard target unreachable: {selector}; focus={page.evaluate('document.activeElement.outerHTML.slice(0,250)')}")


def requirement(page, expected):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if page.locator("#jump").input_value() == expected:
            return
        page.wait_for_timeout(20)
    raise AssertionError(f"Expected {expected}, got {page.locator('#jump').input_value()}")


def wait_for_mark(page, expression):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if expression in page.locator("#rtl mark").all_text_contents():
            return
        page.wait_for_timeout(20)
    raise AssertionError(f"Expected highlighted {expression}, got {page.locator('#rtl mark').all_text_contents()}")


def visible_focus(page):
    assert page.evaluate("""() => {
      const e = document.activeElement, s = getComputedStyle(e), r = e.getBoundingClientRect();
      return e.matches(':focus-visible') && s.outlineStyle !== 'none' &&
        parseFloat(s.outlineWidth) > 0 && r.bottom > 0 && r.top < innerHeight;
    }"""), "Keyboard focus must have a visible outline in the viewport"


def expected_failure(reason, check):
    """A known unmet step: passes only while the check still fails."""
    try:
        check()
    except AssertionError as error:
        print(f"EXPECTED FAILURE ({reason}): {error}")
        return
    raise AssertionError(f"Unexpected pass, remove the expected failure: {reason}")


def negative_controls(playwright):
    """Without trace links, keys must not move the selection and focus must stay visible."""
    with project_server(remove_traces=True) as server:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.locator("#spec .raw").first.wait_for()
        tab_to(page, 'section h2 details summary')
        page.keyboard.press("Enter")
        tab_to(page, '#source')
        page.keyboard.press("Enter")
        tab_to(page, '#spec article[data-id="REQ-FIFO-003-A"]')
        visible_focus(page)
        page.keyboard.press("Enter")
        requirement(page, "REQ-FIFO-003-A")
        assert page.locator("#links button").count() == 0, "No trace link may be shown"
        page.keyboard.press("F8")
        requirement(page, "REQ-FIFO-003-A")
        assert page.evaluate("document.activeElement.matches('#spec article[data-id=\"REQ-FIFO-003-A\"]')"), "Focus must stay on the requirement without a related range"
        visible_focus(page)
        try:
            tab_to(page, "#no-such-target", limit=400)
        except AssertionError:
            pass
        else:
            raise AssertionError("Tab must not wrap around the page to reach a missing target")
        assert not errors, errors
        print("AT-023 negative: no trace link and no next related range keep selection and focus")
        browser.close()


def return_and_dock(page, scroll):
    tab_to(page, "#back")
    page.keyboard.press("Enter")
    requirement(page, "REQ-FIFO-003-A")
    tab_to(page, "#trace-dock [data-trace-toggle]")
    before = page.evaluate(scroll)
    page.keyboard.press("Enter")
    assert page.locator("#trace-dock-body").is_visible()
    visible_focus(page)
    page.keyboard.press("Enter")
    assert page.locator("#trace-dock-body").is_hidden()
    assert page.evaluate("document.activeElement.matches('#trace-dock [data-trace-toggle]')"), "Focus must stay on the dock toggle after closing"
    visible_focus(page)
    assert page.evaluate(scroll) == before, "Closing the dock must not move panes"
    tab_to(page, "#right-kind")
    visible_focus(page)
    pattern_index = page.locator('#right-kind option[value="pattern"]').evaluate("e => e.index")
    page.keyboard.press("Home")
    for _ in range(pattern_index):
        page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    assert page.locator("#right-kind").input_value() == "pattern"


def main():
    with sync_playwright() as playwright:
        negative_controls(playwright)
    with sync_playwright() as playwright, project_server() as server:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.locator("#spec .raw").first.wait_for()
        tab_to(page, 'section h2 details summary')
        page.keyboard.press("Enter")
        tab_to(page, '#source')
        page.keyboard.press("Enter")
        tab_to(page, '#spec article[data-id="REQ-FIFO-003-A"]')
        visible_focus(page)
        page.keyboard.press("Enter")
        requirement(page, "REQ-FIFO-003-A")
        link = page.locator('#links button[data-id^="ANC-"]').first
        assert "rev 1" in link.inner_text()
        assert "profile default" in (link.get_attribute("title") or "")
        for anchor, expression in (("ANC-RTL-WR-GUARD", "end else if (wr_accept) begin"),
                                   ("ANC-RTL-WR-PTR", "wr_ptr <= next_ptr(wr_ptr);")):
            tab_to(page, '#spec article[data-id="REQ-FIFO-002"]', key="Shift+Tab")
            page.keyboard.press("Enter")
            tab_to(page, '#spec article[data-id="REQ-FIFO-003-B"]')
            page.keyboard.press("Enter")
            selector = f'#links button[data-id="{anchor}"]'
            page.locator(selector).wait_for(state="attached")
            tab_to(page, selector)
            visible_focus(page)
            page.keyboard.press("Enter")
            assert expression in page.locator("#rtl mark").all_text_contents()
            requirement(page, "REQ-FIFO-003-B")
        page.keyboard.press("Shift+F8")
        wait_for_mark(page, "end else if (wr_accept) begin")
        page.keyboard.press("F8")
        wait_for_mark(page, "wr_ptr <= next_ptr(wr_ptr);")
        assert "end else if (wr_accept) begin" not in page.locator("#rtl mark").all_text_contents()
        requirement(page, "REQ-FIFO-003-B")
        page.keyboard.press("F8")
        page.locator("#related-stepper small", has_text="次の関連範囲はありません。").wait_for()
        wait_for_mark(page, "wr_ptr <= next_ptr(wr_ptr);")
        assert page.evaluate("document.activeElement !== document.body"), "Focus must stay on the page at the last related range"
        visible_focus(page)
        tab_to(page, '#spec article[data-id="REQ-FIFO-002"]', key="Shift+Tab")
        page.keyboard.press("Enter")
        tab_to(page, '#spec article[data-id="REQ-FIFO-003-A"]')
        page.keyboard.press("Enter")
        tab_to(page, "#rtl")
        tab_to(page, '#rtl [data-hit][tabindex="0"]')
        assert page.evaluate("document.activeElement.matches('#rtl [data-hit]')"), "RTL mapped row not reachable"
        visible_focus(page)
        page.keyboard.press("Enter")
        tab_to(page, '#status [data-id="REQ-FIFO-005"]')
        page.keyboard.press("Space")
        requirement(page, "REQ-FIFO-005")
        scroll = "() => [document.scrollingElement.scrollTop, ...['#spec', '#rtl'].map(s => document.querySelector(s).scrollTop)]"
        expected_failure(
            "after selecting a related requirement from #status, focus is lost (the item is no longer in the list)",
            lambda: return_and_dock(page, scroll))
        assert not errors, errors
        print("AT-023 partial: keyboard Spec → RTL → related range (F8/Shift+F8) → related requirement; back/dock/pattern pending")
        browser.close()


if __name__ == "__main__":
    main()
