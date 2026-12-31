"""Bounded source windows advance and retreat through ordinary scrolling."""
from pathlib import Path
from threading import Thread
import shutil
import sys
import tempfile
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

def main():
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        project = shutil.copytree(Path(__file__).resolve().parents[1] / 'examples/sync_fifo', Path(folder) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        with (project / "rtl/sync_fifo.sv").open("ab") as stream:
            stream.write(b"\n" + b"// generated line\n" * 800)
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page()
                errors = []
                failed = []
                page.on("response", lambda response: failed.append((response.status, response.url))
                        if response.status >= 400 else None)
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                pane = page.locator("#rtl")
                try:
                    expect(pane.locator(".row").first).to_be_attached(timeout=20000)
                except AssertionError:
                    print("Failed requests:", failed, "Page errors:", errors)
                    raise
                field = pane.locator(".paging input")
                # Allow the initial linked jump to finish centering.
                page.wait_for_timeout(500)
                pane.evaluate("(el) => {el.scrollTop = el.scrollHeight}")
                expect(field).not_to_have_value("1")
                assert pane.locator(".row").count() <= 192
                forward = int(pane.locator(".paging input").input_value())
                pane.evaluate("(el) => {el.scrollTop = 0}")
                expect(field).not_to_have_value(str(forward))
                assert int(field.input_value()) < forward
                assert not errors, errors
                # Capture the real comparison workspace in both themes.
                page.locator('#jump').select_option('REQ-FIFO-005')
                expect(page.locator('#spec .selected').first).to_be_attached()
                evidence = Path(__file__).resolve().parents[1] / 'evidence/browser/multiline-source-location'
                evidence.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(evidence / 'dark.png'))
                page.locator('#theme').evaluate('(button) => button.click()')
                page.screenshot(path=str(evidence / 'light.png'))
                # A single source line can be vertically visible and horizontally clipped.
                page.evaluate("""async () => {
                  const {setupSourceLocations}=await import('/features/spec-rtl/source-location.mjs')
                  const host=document.createElement('section'), pane=document.createElement('div')
                  pane.id='horizontal-fixture';pane.style.cssText='width:200px;height:80px;overflow:auto;white-space:pre'
                  const row=document.createElement('div');row.className='row';row.dataset.sourceLine='1'
                  row.style.width='max-content';row.textContent='x'.repeat(1000);pane.append(row)
                  const second=row.cloneNode(true);second.dataset.sourceLine='2';pane.append(second)
                  host.append(pane);document.body.append(host)
                  const view={art:'A',first:1,rows:['','']}
                  const locations=setupSourceLocations({horizontal:pane},()=>view,()=>{})
                  locations.set('horizontal',{artifact:'A',snapshot:{span:{startLine:1,endLine:2,startColumn:700,endColumn:5}}})
                }""")
                jump = page.locator('section:has(#horizontal-fixture) .source-location-jump')
                expect(jump).to_contain_text('→')
                jump.click()
                page.wait_for_function("document.querySelector('#horizontal-fixture').scrollLeft > 0")
            finally:
                browser.close()
                server.shutdown()


if __name__ == '__main__':
    main()
