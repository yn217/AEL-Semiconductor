"""Focused desktop browser zoom and theme check (Edge + Playwright)."""
from pathlib import Path
from threading import Thread
import json
import os
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with tempfile.TemporaryDirectory() as temp, serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        extension = Path(temp) / "extension"
        extension.mkdir()
        (extension / "manifest.json").write_text(json.dumps({
            "manifest_version": 3, "name": "Local zoom test", "version": "1.0",
            "permissions": ["tabs"], "background": {"service_worker": "worker.js"}
        }), encoding="utf8")
        (extension / "worker.js").write_text("chrome.runtime.onInstalled.addListener(() => {});", encoding="utf8")
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            context = pw.chromium.launch_persistent_context(
                str(Path(temp) / "profile"), channel="msedge", headless=True,
                no_viewport=True, ignore_default_args=["--disable-extensions"],
                args=["--window-size=1920,1080", f"--disable-extensions-except={extension}", f"--load-extension={extension}"])
            try:
                worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=10000)
                page = context.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                expect(page.locator("#spec .raw").first).to_be_visible()
                expect(page.locator("#rtl .row").first).to_be_visible()
                base_width = page.evaluate("innerWidth")
                for zoom in (1, 1.25, 1.5):
                    actual = worker.evaluate("""async ({url, zoom}) => {
                      const tabs=await chrome.tabs.query({});
                      const tab=tabs.find(t=>t.url===url);
                      if(!tab)throw Error('test tab missing');
                      await chrome.tabs.setZoom(tab.id,zoom);
                      return await chrome.tabs.getZoom(tab.id);
                    }""", {"url": page.url, "zoom": zoom})
                    assert abs(actual - zoom) < 0.01, (actual, zoom)
                    page.wait_for_function("width => Math.abs(innerWidth-width) < 4", arg=base_width / zoom)
                    if page.evaluate("innerWidth < 1280"):
                        expect(page.locator("#work-navigator")).to_be_hidden()
                        page.locator("#navigator-toggle").click()
                        expect(page.locator("#work-navigator")).to_be_visible()
                        page.locator("#work-navigator [data-close]").click()
                        expect(page.locator("#work-navigator")).to_be_hidden()
                    for theme in ("dark", "light"):
                        current = page.evaluate("document.body.classList.contains('light') ? 'light' : 'dark'")
                        if current != theme:
                            page.locator('details:has(#theme) > summary').click()
                            page.locator("#theme").click()
                        assert page.evaluate("document.body.classList.contains('light')") == (theme == "light")
                        metrics = page.evaluate("""() => ({width:innerWidth, scroll:document.documentElement.scrollWidth,
                          footer:document.querySelector('footer').getBoundingClientRect().bottom, height:innerHeight,
                          spec:document.querySelector('#spec').getBoundingClientRect().width,
                          rtl:document.querySelector('#rtl').getBoundingClientRect().width})""")
                        assert metrics["scroll"] <= metrics["width"] and metrics["footer"] <= metrics["height"], (zoom, theme, metrics)
                        assert min(metrics["spec"], metrics["rtl"]) >= 300, (zoom, theme, metrics)
                        if output := os.environ.get("SAEL_UI_EVIDENCE"):
                            directory = Path(output)
                            directory.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(directory / f"zoom-{zoom}-{theme}.png"))
            finally:
                context.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
