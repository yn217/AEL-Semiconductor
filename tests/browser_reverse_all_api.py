"""AT-007/UIA-09: 100 selections, then every held /api/ response is released in reverse order."""
import json
from pathlib import Path
import sys
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve

IDS = ("REQ-FIFO-002", "REQ-FIFO-005")
SNAPSHOT = """() => ({
  jump: document.querySelector('#jump').value,
  status: document.querySelector('#status').textContent.trim(),
  spec: [...document.querySelectorAll('#spec .selected')].map(e => e.textContent.trim()),
  rtl: [...document.querySelectorAll('#rtl [data-hit], #rtl .selected')].map(e => e.textContent.trim()),
})"""
FRAMES = "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"


def settle(page, final):
    page.wait_for_function("id => document.querySelector('#status').textContent.startsWith(id)", arg=final)
    page.wait_for_function("() => document.querySelectorAll('#rtl .mapped, #rtl [data-hit]').length > 0")
    page.evaluate(FRAMES)
    page.wait_for_timeout(300)
    return page.evaluate(SNAPSHOT)


def open_page(browser, url, final):
    page = browser.new_page(viewport={"width": 1600, "height": 1000})
    page.goto(url)
    page.locator(f'#jump option[value="{final}"]').wait_for(state="attached", timeout=30000)
    return page


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = ROOT / "examples/sync_fifo"
        server.state = serve.State(server)
        with patch.object(serve, "EAGER_LIMIT", 0):
            server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/"
        final = IDS[1]
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    ref = open_page(browser, url, final)
                    ref.locator("#jump").select_option(final)
                    expected = settle(ref, final)
                    assert expected["spec"] and expected["rtl"], expected
                    ref.close()

                    page = open_page(browser, url, final)
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    held = []

                    def hold(route):
                        held.append((route, route.fetch()))

                    page.route("**/api/**", hold)
                    page.evaluate("() => { window.__jumpChanges = 0; document.querySelector('#jump').addEventListener('change', () => window.__jumpChanges++) }")
                    for step in range(1, 101):
                        page.locator("#jump").select_option(IDS[0] if step % 2 else final)
                    page.wait_for_timeout(1500)
                    assert held, "no API traffic held"
                    assert all(r.status < 500 for _, r in held)
                    paths = sorted({r.url.split("/api/")[1].split("/")[0].split("?")[0] for _, r in held})
                    page.unroute("**/api/**", hold)
                    api_requests = []
                    page.on("request", lambda r: api_requests.append(r.url) if "/api/" in r.url else None)
                    aborted = 0
                    for route, response in reversed(held):
                        try:
                            route.fulfill(response=response)
                        except Exception as error:
                            if "already handled" not in str(error):
                                raise
                            aborted += 1
                        page.evaluate(FRAMES)
                    actual = settle(page, final)
                    assert actual == expected, (actual, expected)
                    assert not errors, errors
                    requests_after_settle, changes_after_settle = len(api_requests), page.evaluate("() => window.__jumpChanges")
                    page.wait_for_timeout(1500)
                    assert len(api_requests) == requests_after_settle, api_requests[requests_after_settle:]
                    assert page.evaluate("() => window.__jumpChanges") == changes_after_settle, "selection events kept firing"
                    print(json.dumps({"case": "AT-007", "selections": 100, "heldApiResponses": len(held), "abortedByApp": aborted,
                                      "apiKinds": paths, "final": final, "browser": browser.version,
                                      "passed": True}, ensure_ascii=False))
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
