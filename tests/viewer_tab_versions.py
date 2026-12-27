"""Pinned tabs survive reload and never silently replace changed source bytes."""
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
        project = shutil.copytree(serve.PROJECT, Path(folder) / "fifo",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                bar = page.locator("#artifact-tabs")
                bar.get_by_text("＋ ファイル").click()
                picker = page.get_by_role("dialog", name="比較ファイルを開く")
                picker.get_by_role("searchbox").fill("sync_fifo.sv")
                expect(picker.locator("[data-results] button").first).to_contain_text("sync_fifo.sv")
                with page.expect_response(lambda r: r.url.endswith("/api/v1/source-pin")) as pin:
                    picker.locator("[data-results] button").first.click()
                assert pin.value.ok
                expect(bar.locator("button.on")).not_to_contain_text("保存中")
                expect(page.locator("#rtl .row").first).to_be_attached()
                page.reload()
                expect(bar.locator("button.on")).to_contain_text("sync_fifo.sv")
                expect(page.locator("#rtl .row").first).to_be_attached()
                with (project / "rtl/sync_fifo.sv").open("ab") as stream:
                    stream.write(b"\n// new revision\n")
                server.state.refresh()
                page.reload()
                expect(bar.locator("button.on")).to_contain_text("旧版")
                expect(page.locator("#rtl .row").first).to_be_attached()
                expect(page.locator("#rtl")).not_to_contain_text("new revision")
                page.locator("#rtl .row").first.click()
                page.keyboard.press("Control+f")
                search = page.locator("#source-search")
                search.locator("input[type=search][required]").fill("module sync_fifo")
                search.locator("input[type=search][required]").press("Enter")
                expect(search.locator("[data-results] button").first).to_be_visible()
                search.locator("[data-results] button").first.click()
                expect(page.locator("#rtl mark").first).to_contain_text("module sync_fifo")
                bar.get_by_text("現行版を開く").click()
                expect(page.locator("#rtl .row").first).to_be_attached()
                expect(bar.locator("button.on")).not_to_contain_text("旧版")
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
