"""Focused desktop browser zoom and theme check (Edge + Playwright)."""
from pathlib import Path
from threading import Thread
import json
import os
import sys
import tempfile
import platform
import subprocess

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    observations = []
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
            for width, height in ((1280, 720), (1920, 1080), (2560, 1440)):
                observations.extend(check_window(pw, temp, extension, server.server_port, width, height))
        finally:
            server.shutdown()
            thread.join()
    if report := os.environ.get("SAEL_ZOOM_REPORT"):
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        Path(report).parent.mkdir(parents=True, exist_ok=True)
        Path(report).write_text(json.dumps({"baseSha": sha,
            "trackedWorkingTreeDirty": subprocess.run(["git", "diff", "--quiet", "HEAD"], check=False).returncode != 0,
            "os": platform.platform(),
            "scope": "Actual tab zoom; requested window sizes. Physical display resolutions are unchanged.",
            "observations": observations}, indent=2) + "\n", encoding="utf8")


def check_window(pw, temp, extension, port, width, height):
    observations = []
    context = pw.chromium.launch_persistent_context(
        str(Path(temp) / f"profile-{width}-{height}"), channel="msedge", headless=True,
        no_viewport=True, ignore_default_args=["--disable-extensions"],
        args=[f"--window-size={width},{height}", f"--disable-extensions-except={extension}", f"--load-extension={extension}"])
    try:
        worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=10000)
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{port}/")
        expect(page.locator("#spec .raw").first).to_be_visible()
        expect(page.locator("#rtl .row").first).to_be_visible()
        base_width, base_height, outer_width, outer_height = page.evaluate(
            "[innerWidth, innerHeight, outerWidth, outerHeight]")
        assert abs(outer_width - width) <= 2 and abs(outer_height - height) <= 2, (
            "Window size not applied", (width, height), (outer_width, outer_height))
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
                  footer:document.querySelector('body>footer').getBoundingClientRect().bottom, height:innerHeight,
                  spec:document.querySelector('#spec').getBoundingClientRect().width,
                  rtl:document.querySelector('#rtl').getBoundingClientRect().width})""")
                assert metrics["scroll"] <= metrics["width"], (zoom, theme, metrics)
                collisions = page.evaluate("""() => {
                  const controls = [...document.querySelectorAll('#workspace h2 button,#workspace h2 select,body>footer button,body>footer select')]
                    .filter(el => el.getClientRects().length && !el.closest('details:not([open])'))
                  const boxes = controls.map(el => el.getBoundingClientRect())
                  const clipped = controls.filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.textContent.trim())
                  const overlapping = []
                  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
                    const a = boxes[i], b = boxes[j]
                    if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1)
                      overlapping.push([controls[i].textContent.trim(), controls[j].textContent.trim()])
                  }
                  return {clipped, overlapping}
                }""")
                assert not collisions["clipped"] and not collisions["overlapping"], (width, zoom, theme, collisions)
                if metrics["footer"] > metrics["height"] + 1:
                    assert (metrics["width"] <= 900 and metrics["height"] <= 550) or (
                        metrics["width"] > 900 and metrics["height"] <= 760), metrics
                    page.locator("body>footer").scroll_into_view_if_needed()
                    expect(page.locator("body>footer")).to_be_in_viewport()
                    page.evaluate("window.scrollTo(0, 0)")
                if metrics["width"] <= 900:
                    expect(page.locator("#pane-switch")).to_be_visible()
                    page.locator('[data-pane="spec"]').click()
                    expect(page.locator("#spec")).to_be_visible()
                    assert page.locator("#spec").evaluate("e => e.getBoundingClientRect().height") >= 110
                    page.locator('[data-pane="right"]').click()
                    expect(page.locator("#rtl")).to_be_visible()
                    rtl_height = page.locator("#rtl").evaluate("e => e.getBoundingClientRect().height")
                    assert rtl_height >= 100, (width, zoom, theme, rtl_height)
                    page.locator('[data-pane="spec"]').click()
                else:
                    assert min(metrics["spec"], metrics["rtl"]) >= 300, (width, zoom, theme, metrics)
                observations.append({"requestedWindow": [width, height], "zoom": actual, "theme": theme,
                    "viewport": [metrics["width"], page.evaluate("innerHeight")],
                    "screenCss": page.evaluate("[screen.width, screen.height]"), "layout": metrics})
                if output := os.environ.get("SAEL_UI_EVIDENCE"):
                    directory = Path(output)
                    directory.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(directory / f"zoom-{width}-{height}-{zoom}-{theme}.png"))
        print(f"Window {base_width}x{base_height}: 100/125/150%, dark/light")
    finally:
        context.close()
    return observations


if __name__ == "__main__":
    main()
