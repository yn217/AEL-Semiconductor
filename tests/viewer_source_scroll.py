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
        project = shutil.copytree(serve.PROJECT, Path(folder) / "fixture",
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
                # Scroll through the overlap so the next window retains a
                # visible source anchor.
                pane.hover()
                for _ in range(12):
                    page.mouse.wheel(0, 600)
                    page.wait_for_timeout(150)
                    if field.input_value() != "1":
                        break
                expect(field).not_to_have_value("1")
                assert pane.locator(".row").count() <= 192
                forward = int(pane.locator(".paging input").input_value())
                pane.hover()
                for _ in range(12):
                    page.mouse.wheel(0, -600)
                    page.wait_for_timeout(150)
                    if field.input_value() != str(forward):
                        break
                expect(field).not_to_have_value(str(forward))
                assert int(field.input_value()) < forward
                assert not errors, errors
            finally:
                browser.close()
                server.shutdown()


if __name__ == '__main__':
    main()
