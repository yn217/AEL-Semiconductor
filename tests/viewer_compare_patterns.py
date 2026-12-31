from viewer_helpers import enable_follow, show_candidate
"""Opt-in browser regression for simultaneous specification, RTL and pattern views."""
from pathlib import Path
import os
import sys
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from playwright.sync_api import expect, sync_playwright


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator("#jump").select_option("REQ-FIFO-003-A")
                enable_follow(page)
                show_candidate(page)
                expect(page.locator("#rtl mark").first).to_contain_text("wr_accept")
                expect(page.locator(".link-overlay > path[d]:not([d=\"\"])").first).to_be_visible()
                page.locator('details:has(#compare-pattern-toggle) > summary').click()
                page.locator("#compare-pattern-toggle").click()
                panel = page.locator("#compare-patterns")
                expect(panel).to_be_visible()
                expect(page.locator("#spec .raw").first).to_be_visible()
                expect(page.locator("#rtl .row").first).to_be_visible()
                divider = page.get_by_role("separator", name="RTL と検証パタンの幅")
                expect(divider).to_be_visible()
                before = page.locator("#rtl").bounding_box()["width"]
                divider.focus()
                divider.press("ArrowRight")
                assert page.locator("#rtl").bounding_box()["width"] > before
                divider.press("ArrowLeft")
                box = divider.bounding_box()
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 30)
                page.mouse.down()
                page.mouse.move(box["x"] + 35, box["y"] + 30)
                page.mouse.up()
                assert page.locator("#rtl").bounding_box()["width"] > before
                divider.focus()
                divider.press("ArrowLeft")
                panel.get_by_label("併記する検証パタン").select_option("VP-FIFO-003-01")
                checkpoint = panel.locator(".compare-check button").first
                expect(checkpoint).to_be_visible()
                # Selecting a checkpoint should keep the mounted source windows.
                page.evaluate("""() => {
                  window.__comparisonRows = ['#spec', '#rtl'].map(s => document.querySelector(s).firstElementChild)
                }""")
                checkpoint.click()
                expect(checkpoint).to_have_attribute("aria-pressed", "true")
                assert page.evaluate("""() => ['#spec', '#rtl'].every((s, i) =>
                  document.querySelector(s).firstElementChild === window.__comparisonRows[i])""")
                expect(checkpoint).to_be_focused()
                expect(panel.locator(".compare-sva-code .row.selected").first).to_be_visible()
                expect(page.locator("#rtl")).to_be_visible()
                page.wait_for_function("""() => {
                  const pane=document.querySelector('#rtl'), mark=pane.querySelector('mark');
                  if(!mark)return false;
                  const p=pane.getBoundingClientRect(), m=mark.getBoundingClientRect();
                  return m.bottom>p.top && m.top<p.bottom && m.right>p.left && m.left<p.right;
                }""", timeout=5000)
                evidence = os.environ.get("SAEL_UI_EVIDENCE")
                if evidence:
                    output = Path(evidence)
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(output / "spec-rtl-pattern-dark.png"))
                    page.locator('details:has(#theme) > summary').click()
                    page.locator("#theme").click()
                    page.screenshot(path=str(output / "spec-rtl-pattern-light.png"))
                panel.get_by_text("全パタンを開く").click()
                expect(page.locator("#right-kind")).to_have_value("pattern")
                expect(panel).to_be_hidden()
                page.locator("#right-kind").select_option("rtl")
                expect(panel).to_be_visible()
                page.locator('details:has(#compare-pattern-toggle) > summary').click()
                page.locator("#compare-pattern-toggle").click()
                expect(panel).to_be_hidden()
                assert not errors, errors
            finally:
                browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
