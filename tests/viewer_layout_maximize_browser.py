"""docs/77 6.3: layout maximize is temporary; the restore ratio is kept and nothing is persisted."""
from pathlib import Path
from threading import Thread
import sys
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

SPLIT_KEYS = "Object.keys(localStorage).filter(k=>k.startsWith('sael:split:')).sort().map(k=>[k,localStorage.getItem(k)])"

if __name__ == "__main__":
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            workspace = page.locator("#workspace")
            expect(page.locator("#spec")).to_be_visible(timeout=20000)
            splitter = page.locator("#workspace > input")
            splitter.focus()
            for _ in range(5):
                page.keyboard.press("ArrowRight")
            page.wait_for_timeout(600)
            before_left = workspace.evaluate("el => el.style.getPropertyValue('--left')")
            before_value = splitter.input_value()
            before_storage = page.evaluate(SPLIT_KEYS)
            assert before_left and before_storage, (before_left, before_storage)

            page.locator('[data-max-pane="right"]').click()
            expect(workspace).to_have_class(__import__("re").compile("max-right"))
            expect(page.locator("#spec")).to_be_hidden()
            expect(splitter).to_be_hidden()
            page.wait_for_timeout(600)
            assert page.evaluate(SPLIT_KEYS) == before_storage
            assert workspace.evaluate("el => el.style.getPropertyValue('--left')") == before_left

            page.locator('[data-max-pane="right"]').click()
            expect(workspace).not_to_have_class(__import__("re").compile("max-"))
            expect(page.locator("#spec")).to_be_visible()
            page.wait_for_timeout(300)
            assert workspace.evaluate("el => el.style.getPropertyValue('--left')") == before_left
            assert splitter.input_value() == before_value
            assert page.evaluate(SPLIT_KEYS) == before_storage

            page.locator('[data-max-pane="spec"]').click()
            expect(workspace).to_have_class(__import__("re").compile("max-spec"))
            page.reload()
            expect(page.locator("#spec")).to_be_visible(timeout=20000)
            assert page.evaluate(SPLIT_KEYS) == before_storage
            assert not errors, errors
        finally:
            browser.close()
            server.shutdown()
