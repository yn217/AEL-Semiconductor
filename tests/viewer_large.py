"""Isolated windowed browser check, no changes to the original project."""
import shutil
import sys
import tempfile
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    project = shutil.copytree(serve.PROJECT, Path(folder) / "fixture")
    path = project / "rtl/sync_fifo.sv"
    path.write_bytes(b"// sample\r\n" * 999999 + b"endmodule")
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project, server.sources = project, {}
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.set_default_timeout(8000)
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        field = page.locator("#rtl input")
        field.fill("1000000")
        field.press("Enter")
        page.locator("#rtl .row", has_text="endmodule").wait_for()
        assert page.locator("#rtl .row").count() == 192
        assert page.locator("#notice").inner_text()
        assert not page.locator("#rtl mark").count()
        with path.open("ab") as stream:
            stream.write(b"\n")
        field.fill("45678")
        field.press("Enter")
        page.locator("#rtl", has_text="版が変わりました").wait_for()
        browser.close()
        server.shutdown()
